"""Services Google : PageSpeed et Search Console pour le SEO, Google Ads pour les campagnes.

Une seule connexion OAuth (le compte Google de l'utilisateur) donne accès à Search Console en lecture et à
Google Ads. PageSpeed n'a pas besoin de connexion. Les campagnes Google Ads sont toujours créées en pause,
avec le budget du plan : c'est l'utilisateur qui les active dans Google Ads, puisqu'elles dépensent de l'argent.
"""
import base64
import json
import logging
import re
from datetime import date, datetime, timedelta
from urllib.parse import quote, urlencode

import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker

from .config import settings
from .db import ConnexionGoogle, cle_espace

AUTORISATION = "https://accounts.google.com/o/oauth2/v2/auth"
JETON = "https://oauth2.googleapis.com/token"
REVOCATION = "https://oauth2.googleapis.com/revoke"
PORTEES = (
    "openid",
    "email",
    "https://www.googleapis.com/auth/webmasters.readonly",
    "https://www.googleapis.com/auth/adwords",
)
PAGESPEED = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
SEARCH_CONSOLE = "https://www.googleapis.com/webmasters/v3/sites"


class ErreurGoogle(Exception):
    """Appel Google refusé ; le message est lisible par l'utilisateur."""


log = logging.getLogger(__name__)
# Ajouté au texte de l'expert quand une source manque : pas de chiffre inventé, pas de détail technique au client.
CONSIGNE_SOURCE_ABSENTE = (
    "N'invente aucun chiffre pour cette source. Ne donne au client aucune explication technique ni consigne de "
    "configuration : indique simplement que ces mesures seront ajoutées dès qu'elles seront disponibles."
)

def configure() -> bool:
    """Connexion OAuth possible (identifiants de l'application Google Cloud renseignés)."""
    return bool(settings().google_client_id and settings().google_client_secret)


def ads_configure() -> bool:
    return bool(settings().google_ads_developer_token and _client_ads())


def _client_ads() -> str:
    return re.sub(r"\D", "", settings().google_ads_customer_id)


def _message(reponse: httpx.Response) -> str:
    try:
        erreur = reponse.json().get("error")
    except ValueError:
        return reponse.text[:300]
    if isinstance(erreur, dict):
        # Google Ads détaille la cause dans details[].errors[].message.
        details = [
            e.get("message", "")
            for d in erreur.get("details", [])
            for e in (d.get("errors") or [])
        ]
        return "; ".join(filter(None, [erreur.get("message", ""), *details]))[:500]
    return str(erreur or reponse.text)[:300]


async def _appel(methode: str, url: str, **options) -> dict:
    try:
        async with httpx.AsyncClient(timeout=90) as http:
            reponse = await http.request(methode, url, **options)
    except httpx.HTTPError as e:
        raise ErreurGoogle(f"Google injoignable : {e}") from e
    if reponse.status_code >= 400:
        raise ErreurGoogle(f"Google ({reponse.status_code}) : {_message(reponse)}")
    return reponse.json() if reponse.content else {}


# --- Connexion OAuth ----------------------------------------------------------------------------


def url_autorisation(etat: str) -> str:
    return AUTORISATION + "?" + urlencode({
        "client_id": settings().google_client_id,
        "redirect_uri": settings().google_redirect_uri,
        "response_type": "code",
        "scope": " ".join(PORTEES),
        # offline + consent : Google renvoie un jeton de rafraîchissement durable.
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": etat,
    })


async def echanger_code(code: str) -> tuple[str, str]:
    """Renvoie (jeton de rafraîchissement, adresse e-mail du compte connecté)."""
    jetons = await _appel("POST", JETON, data={
        "code": code,
        "client_id": settings().google_client_id,
        "client_secret": settings().google_client_secret,
        "redirect_uri": settings().google_redirect_uri,
        "grant_type": "authorization_code",
    })
    if not jetons.get("refresh_token"):
        raise ErreurGoogle("Google n'a pas renvoyé de jeton durable : reconnectez le compte")
    email = ""
    if jetons.get("id_token"):
        # Le jeton d'identité vient directement de Google (HTTPS) : on lit son contenu sans le revérifier.
        charge = jetons["id_token"].split(".")[1]
        email = json.loads(base64.urlsafe_b64decode(charge + "=" * (-len(charge) % 4))).get("email", "")
    return jetons["refresh_token"], email


async def jeton_acces(jeton_rafraichissement: str) -> str:
    try:
        jetons = await _appel("POST", JETON, data={
            "refresh_token": jeton_rafraichissement,
            "client_id": settings().google_client_id,
            "client_secret": settings().google_client_secret,
            "grant_type": "refresh_token",
        })
    except ErreurGoogle as e:
        if "invalid_grant" in str(e):
            raise ErreurGoogle("La connexion Google a expiré ou été retirée : reconnectez le compte") from e
        raise
    return jetons["access_token"]


async def revoquer(jeton_rafraichissement: str) -> None:
    try:
        await _appel("POST", REVOCATION, params={"token": jeton_rafraichissement})
    except ErreurGoogle:
        pass  # Déjà révoqué ou expiré : la déconnexion locale suffit.


# --- PageSpeed Insights (sans connexion) -------------------------------------------------------


async def pagespeed(url: str) -> dict:
    """Scores Lighthouse mobile, Core Web Vitals mesurés chez les vrais visiteurs et pistes d'amélioration."""
    params = [("url", url), ("strategy", "mobile"), ("category", "performance"), ("category", "seo")]
    if settings().pagespeed_api_key:
        params.append(("key", settings().pagespeed_api_key))
    try:
        corps = await _appel("GET", PAGESPEED, params=params)
    except ErreurGoogle as e:
        # Sans clé, toutes les applications partagent un même quota, souvent épuisé.
        if "(429)" in str(e) and not settings().pagespeed_api_key:
            raise ErreurGoogle("quota PageSpeed partagé épuisé (PAGESPEED_API_KEY absente)") from e
        raise
    lighthouse = corps.get("lighthouseResult") or {}
    categories = lighthouse.get("categories") or {}
    audits = lighthouse.get("audits") or {}
    terrain = (corps.get("loadingExperience") or {}).get("metrics") or {}

    def score(cle: str) -> int | None:
        valeur = (categories.get(cle) or {}).get("score")
        return None if valeur is None else round(valeur * 100)

    def percentile(cle: str) -> float | None:
        return (terrain.get(cle) or {}).get("percentile")

    pistes = sorted(
        (a for a in audits.values()
         if (a.get("details") or {}).get("type") == "opportunity" and (a.get("score") or 0) < 0.9),
        key=lambda a: -((a.get("details") or {}).get("overallSavingsMs") or 0),
    )
    cls = percentile("CUMULATIVE_LAYOUT_SHIFT_SCORE")
    return {
        "url": url,
        "performance": score("performance"),
        "seo": score("seo"),
        # Mesures réelles (Chrome UX Report), absentes pour les sites peu visités.
        "lcp_ms": percentile("LARGEST_CONTENTFUL_PAINT_MS"),
        "inp_ms": percentile("INTERACTION_TO_NEXT_PAINT"),
        "cls": None if cls is None else cls / 100,
        "lcp_labo": (audits.get("largest-contentful-paint") or {}).get("displayValue"),
        "pistes": [
            {"titre": a.get("title", ""), "gain_ms": round((a.get("details") or {}).get("overallSavingsMs") or 0)}
            for a in pistes[:5]
        ],
    }


def pagespeed_texte(d: dict) -> str:
    lignes = [
        f"PageSpeed Insights (mobile) pour {d['url']} :",
        f"- Score performance : {d['performance']}/100 · score SEO technique : {d['seo']}/100",
    ]
    if d["lcp_ms"] is not None:
        lignes.append(
            f"- Visiteurs réels : LCP {d['lcp_ms'] / 1000:.1f} s · INP {d['inp_ms']} ms · CLS {d['cls']:.2f}"
            if d["inp_ms"] is not None and d["cls"] is not None
            else f"- Visiteurs réels : LCP {d['lcp_ms'] / 1000:.1f} s"
        )
    elif d["lcp_labo"]:
        lignes.append(f"- LCP mesuré en laboratoire : {d['lcp_labo']} (pas assez de visiteurs pour les mesures réelles)")
    lignes += [f"- Piste : {p['titre']} (gain estimé {p['gain_ms']} ms)" for p in d["pistes"]]
    return "\n".join(lignes)


# --- Search Console ----------------------------------------------------------------------------


async def sites(jeton: str) -> list[str]:
    corps = await _appel("GET", SEARCH_CONSOLE, headers={"Authorization": f"Bearer {jeton}"})
    return [s["siteUrl"] for s in corps.get("siteEntry", []) if s.get("permissionLevel") != "siteUnverifiedUser"]


async def search_console(jeton: str, site: str, jours: int = 28) -> dict:
    """Clics, impressions et positions des 28 derniers jours : total, requêtes et pages principales."""
    # Les données de Search Console ont environ trois jours de retard.
    fin = date.today() - timedelta(days=3)
    adresse = f"{SEARCH_CONSOLE}/{quote(site, safe='')}/searchAnalytics/query"
    entete = {"Authorization": f"Bearer {jeton}"}
    periode = {"startDate": (fin - timedelta(days=jours - 1)).isoformat(), "endDate": fin.isoformat()}

    async def requete(dimensions: list[str], limite: int) -> list[dict]:
        corps = await _appel("POST", adresse, headers=entete, json={**periode, "dimensions": dimensions, "rowLimit": limite})
        return corps.get("rows", [])

    total = (await requete([], 1) or [{}])[0]
    return {
        "site": site,
        "debut": periode["startDate"],
        "fin": periode["endDate"],
        "total": {k: total.get(k, 0) for k in ("clicks", "impressions", "ctr", "position")},
        "requetes": await requete(["query"], 15),
        "pages": await requete(["page"], 10),
    }


def search_console_texte(d: dict) -> str:
    t = d["total"]
    lignes = [
        f"Search Console ({d['site']}, du {d['debut']} au {d['fin']}) :",
        f"- Total : {t['clicks']:.0f} clics, {t['impressions']:.0f} impressions, "
        f"CTR {t['ctr'] * 100:.1f} %, position moyenne {t['position']:.1f}",
        "- Requêtes principales (clics · impressions · position) :",
    ]
    lignes += [
        f"  - {r['keys'][0]} : {r['clicks']:.0f} · {r['impressions']:.0f} · {r['position']:.1f}" for r in d["requetes"]
    ]
    lignes.append("- Pages principales (clics · impressions) :")
    lignes += [f"  - {r['keys'][0]} : {r['clicks']:.0f} · {r['impressions']:.0f}" for r in d["pages"]]
    return "\n".join(lignes)


# --- Google Ads --------------------------------------------------------------------------------


def _ads(chemin: str) -> str:
    return f"https://googleads.googleapis.com/{settings().google_ads_api_version}/customers/{_client_ads()}/{chemin}"


def _entetes_ads(jeton: str) -> dict:
    entetes = {"Authorization": f"Bearer {jeton}", "developer-token": settings().google_ads_developer_token}
    gestionnaire = re.sub(r"\D", "", settings().google_ads_login_customer_id)
    if gestionnaire:
        entetes["login-customer-id"] = gestionnaire
    return entetes


async def _creer(jeton: str, service: str, objets: list[dict]) -> list[str]:
    corps = await _appel(
        "POST", _ads(f"{service}:mutate"), headers=_entetes_ads(jeton),
        json={"operations": [{"create": o} for o in objets]},
    )
    return [r["resourceName"] for r in corps.get("results", [])]


def valider_plan(plan: dict) -> dict:
    """Coupe et filtre le plan aux limites de Google Ads ; lève ErreurGoogle s'il reste inutilisable."""
    titres = list(dict.fromkeys(t.strip() for t in plan.get("titres", []) if t.strip() and len(t.strip()) <= 30))[:15]
    descriptions = list(
        dict.fromkeys(d.strip() for d in plan.get("descriptions", []) if d.strip() and len(d.strip()) <= 90)
    )[:4]
    mots_cles = list(dict.fromkeys(m.strip().lower() for m in plan.get("mots_cles", []) if 0 < len(m.strip()) <= 80))[:50]
    url = (plan.get("url_finale") or "").strip()
    budget = float(plan.get("budget_quotidien_eur") or 0)
    problemes = [
        message for condition, message in (
            (len(titres) < 3, "au moins 3 titres de 30 caractères maximum"),
            (len(descriptions) < 2, "au moins 2 descriptions de 90 caractères maximum"),
            (not mots_cles, "au moins un mot-clé"),
            (not url.startswith(("http://", "https://")), "une URL finale (renseignez le site dans le profil de marque)"),
            (budget <= 0, "un budget quotidien"),
        ) if condition
    ]
    if problemes:
        raise ErreurGoogle("Plan incomplet pour Google Ads : il faut " + ", ".join(problemes))
    return {**plan, "titres": titres, "descriptions": descriptions, "mots_cles": mots_cles, "url_finale": url,
            "budget_quotidien_eur": round(budget, 2)}


async def creer_campagne(jeton: str, plan: dict) -> str:
    """Crée une campagne Search en pause (budget, groupe d'annonces, mots-clés, annonce responsive).

    Renvoie le nom de ressource de la campagne. En cas d'erreur après la création de la campagne,
    elle reste en pause dans le compte : rien n'est diffusé.
    """
    nom = f"{plan['nom'][:90]} · Simplmarket {datetime.now():%d/%m %H:%M}"
    # Montant en micro-unités de la devise du compte, multiple de 10 000.
    micros = max(10_000, round(plan["budget_quotidien_eur"] * 100) * 10_000)
    (budget,) = await _creer(jeton, "campaignBudgets", [
        {"name": f"Budget · {nom}", "amountMicros": str(micros), "deliveryMethod": "STANDARD", "explicitlyShared": False},
    ])
    (campagne,) = await _creer(jeton, "campaigns", [{
        "name": nom,
        "status": "PAUSED",
        "advertisingChannelType": "SEARCH",
        "campaignBudget": budget,
        # Maximiser les clics dans la limite du budget.
        "targetSpend": {},
        "networkSettings": {"targetGoogleSearch": True, "targetSearchNetwork": True, "targetContentNetwork": False},
        # Obligatoire depuis le règlement européen sur la publicité politique.
        "containsEuPoliticalAdvertising": "DOES_NOT_CONTAIN_EU_POLITICAL_ADVERTISING",
    }])
    (groupe,) = await _creer(jeton, "adGroups", [
        {"name": f"Groupe principal · {nom}", "campaign": campagne, "status": "ENABLED", "type": "SEARCH_STANDARD"},
    ])
    await _creer(jeton, "adGroupCriteria", [
        {"adGroup": groupe, "status": "ENABLED", "keyword": {"text": m, "matchType": "PHRASE"}} for m in plan["mots_cles"]
    ])
    await _creer(jeton, "adGroupAds", [{
        "adGroup": groupe,
        "status": "ENABLED",
        "ad": {
            "finalUrls": [plan["url_finale"]],
            "responsiveSearchAd": {
                "headlines": [{"text": t} for t in plan["titres"]],
                "descriptions": [{"text": d} for d in plan["descriptions"]],
            },
        },
    }])
    return campagne


async def metriques(jeton: str, campagnes: list[str]) -> dict[str, dict]:
    """État et résultats des 30 derniers jours des campagnes créées par l'appli."""
    if not campagnes:
        return {}
    liste = ", ".join(f"'{c}'" for c in campagnes)

    async def chercher(requete: str) -> list[dict]:
        corps = await _appel("POST", _ads("googleAds:search"), headers=_entetes_ads(jeton), json={"query": requete})
        return corps.get("results", [])

    # Une campagne sans diffusion sur la période n'a pas de ligne de métriques : son état est lu à part.
    resultats: dict[str, dict] = {}
    for ligne in await chercher(
        "SELECT campaign.resource_name, campaign.status, campaign_budget.amount_micros FROM campaign "
        f"WHERE campaign.resource_name IN ({liste})"
    ):
        resultats[ligne["campaign"]["resourceName"]] = {
            "statut": ligne["campaign"].get("status", ""),
            "budget_quotidien": int((ligne.get("campaignBudget") or {}).get("amountMicros", 0)) / 1e6,
            "impressions": 0, "clics": 0, "cout": 0.0, "conversions": 0.0,
        }
    for ligne in await chercher(
        "SELECT campaign.resource_name, metrics.impressions, metrics.clicks, metrics.cost_micros, metrics.conversions "
        f"FROM campaign WHERE campaign.resource_name IN ({liste}) AND segments.date DURING LAST_30_DAYS"
    ):
        m = ligne.get("metrics", {})
        if (r := resultats.get(ligne["campaign"]["resourceName"])) is not None:
            r.update(
                impressions=int(m.get("impressions", 0)),
                clics=int(m.get("clicks", 0)),
                cout=int(m.get("costMicros", 0)) / 1e6,
                conversions=float(m.get("conversions", 0)),
            )
    return resultats


# --- Données pour l'agent SEO ------------------------------------------------------------------


async def donnees_seo(sessions: async_sessionmaker, demande: str, contexte: str) -> str:
    """Mesures réelles pour l'agent SEO : PageSpeed des URL citées (ou du site), et Search Console si connecté.

    Une source en erreur est signalée dans le texte : l'agent travaille avec ce qui reste.
    """
    parties = []
    site = re.search(r"^Site : (.+)$", contexte, re.M)
    urls = re.findall(r"https?://[^\s)>\]\"']+", demande)[:2]
    if not urls and site:
        adresse = site.group(1).strip()
        urls = [adresse if adresse.startswith("http") else f"https://{adresse}"]
    for url in urls:
        try:
            parties.append(pagespeed_texte(await pagespeed(url)))
        except ErreurGoogle as e:
            # La cause technique est pour l'administrateur ; l'expert reçoit seulement de quoi rester honnête.
            log.warning("PageSpeed indisponible pour %s : %s", url, e)
            parties.append(f"Mesures de vitesse momentanément indisponibles pour {url}. {CONSIGNE_SOURCE_ABSENTE}")

    async with sessions() as session:
        connexion = await session.get(ConnexionGoogle, cle_espace(session))
    if connexion and connexion.site_search_console:
        try:
            jeton = await jeton_acces(connexion.jeton)
            parties.append(search_console_texte(await search_console(jeton, connexion.site_search_console)))
        except ErreurGoogle as e:
            log.warning("Search Console indisponible : %s", e)
            parties.append(f"Données Search Console momentanément indisponibles. {CONSIGNE_SOURCE_ABSENTE}")
    return "\n\n".join(parties)
