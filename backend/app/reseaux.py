"""Réseaux sociaux et régies publicitaires : Meta (Page Facebook, compte Instagram professionnel, Meta Ads)
et LinkedIn (page entreprise, LinkedIn Ads), regroupés pour le client.

Ce que fait l'appli, toujours à l'initiative du client :
- publier (ou programmer) un post approuvé ;
- créer une campagne publicitaire EN PAUSE (Meta) ou en BROUILLON (LinkedIn) : rien n'est dépensé sans lui ;
- lire les statistiques, les commentaires et les messages, et y répondre.

Les versions d'API se règlent dans .env : Meta et LinkedIn retirent régulièrement les anciennes.
"""
import asyncio
import re
import time
from datetime import datetime, timezone
from urllib.parse import quote, urlencode

import httpx

from .config import settings


class ErreurReseau(Exception):
    """Appel refusé par Meta ou LinkedIn ; le message est lisible par le client."""


# Attente entre deux vérifications du traitement d'une image par Instagram.
PAUSE_INSTAGRAM = 2.0

PLATEFORMES = {"meta": "Meta (Facebook et Instagram)", "linkedin": "LinkedIn", "tiktok": "TikTok"}

PORTEES_META = (
    "pages_show_list,pages_read_engagement,pages_manage_posts,pages_manage_engagement,pages_read_user_content,"
    "pages_manage_metadata,"
    "pages_messaging,instagram_basic,instagram_content_publish,instagram_manage_comments,instagram_manage_insights,"
    "instagram_manage_messages,ads_management,ads_read,business_management"
)
PORTEES_LINKEDIN = "w_organization_social r_organization_social rw_organization_admin r_ads rw_ads r_ads_reporting"

# Code géographique LinkedIn des pays proposés au ciblage.
GEO_LINKEDIN = {"FR": "urn:li:geo:105015875", "BE": "urn:li:geo:100565514", "CH": "urn:li:geo:106693272",
                "CA": "urn:li:geo:101174742"}


def configure(plateforme: str) -> bool:
    r = settings()
    if plateforme == "meta":
        return bool(r.meta_app_id and r.meta_app_secret)
    if plateforme == "tiktok":
        return bool(r.tiktok_client_key and r.tiktok_client_secret)
    return bool(r.linkedin_client_id and r.linkedin_client_secret)


def _message(reponse: httpx.Response) -> str:
    try:
        corps = reponse.json()
    except ValueError:
        return reponse.text[:300]
    erreur = corps.get("error") if isinstance(corps, dict) else None
    if isinstance(erreur, dict):
        # Meta : error.error_user_msg est rédigé pour l'utilisateur quand il existe.
        return str(erreur.get("error_user_msg") or erreur.get("message") or erreur)[:400]
    return str(corps.get("message") or corps)[:400] if isinstance(corps, dict) else str(corps)[:400]


async def _appel(methode: str, url: str, nom: str, **options) -> httpx.Response:
    try:
        async with httpx.AsyncClient(timeout=60) as http:
            reponse = await http.request(methode, url, **options)
    except httpx.HTTPError as e:
        raise ErreurReseau(f"{nom} injoignable : {e}") from e
    if reponse.status_code >= 400:
        if _connexion_invalide(reponse):
            raise ErreurReseau(f"La connexion {nom} n'est plus valable : reconnectez le compte dans l'onglet Connecteurs.")
        raise ErreurReseau(f"{nom} ({reponse.status_code}) : {_message(reponse)}")
    return reponse


def _connexion_invalide(reponse: httpx.Response) -> bool:
    """Jeton expiré, révoqué ou invalide (Meta : code 190 ; LinkedIn : 401)."""
    if reponse.status_code == 401:
        return True
    try:
        erreur = reponse.json().get("error")
    except (ValueError, AttributeError):
        return False
    return isinstance(erreur, dict) and erreur.get("code") == 190


# --- Meta : Graph API ----------------------------------------------------------------------------


def _graph(chemin: str) -> str:
    return f"https://graph.facebook.com/{settings().meta_api_version}/{chemin.lstrip('/')}"


async def graph(methode: str, chemin: str, jeton: str, **parametres) -> dict:
    """Appel à la Graph API ; les paramètres partent en requête (GET) ou en JSON (POST)."""
    options = {"params": {**parametres, "access_token": jeton}} if methode == "GET" else {
        "params": {"access_token": jeton}, "json": parametres}
    return (await _appel(methode, _graph(chemin), "Meta", **options)).json()


def meta_url_autorisation(etat: str) -> str:
    r = settings()
    return f"https://www.facebook.com/{r.meta_api_version}/dialog/oauth?" + urlencode({
        "client_id": r.meta_app_id, "redirect_uri": r.meta_redirect_uri, "state": etat,
        "scope": PORTEES_META, "response_type": "code",
    })


async def meta_echanger_code(code: str) -> dict:
    """Jeton utilisateur longue durée (environ 60 jours) et comptes accessibles."""
    r = settings()
    court = (await _appel("GET", _graph("oauth/access_token"), "Meta", params={
        "client_id": r.meta_app_id, "client_secret": r.meta_app_secret,
        "redirect_uri": r.meta_redirect_uri, "code": code,
    })).json()["access_token"]
    long = (await _appel("GET", _graph("oauth/access_token"), "Meta", params={
        "grant_type": "fb_exchange_token", "client_id": r.meta_app_id, "client_secret": r.meta_app_secret,
        "fb_exchange_token": court,
    })).json()
    moi = await graph("GET", "me", long["access_token"], fields="name")
    return {"jeton": long["access_token"], "expire_dans": long.get("expires_in"), "compte": moi.get("name", "")}


async def meta_comptes(jeton: str) -> dict:
    """Pages Facebook (avec leur compte Instagram professionnel lié) et comptes publicitaires."""
    pages = await graph("GET", "me/accounts", jeton,
                        fields="id,name,access_token,instagram_business_account{id,username}", limit=50)
    pubs = await graph("GET", "me/adaccounts", jeton, fields="id,name,currency,account_status", limit=50)
    return {
        "pages": [
            {"id": p["id"], "nom": p["name"], "jeton": p["access_token"],
             "instagram": p.get("instagram_business_account")}
            for p in pages.get("data", [])
        ],
        "comptes_pub": [
            {"id": a["id"], "nom": a.get("name", a["id"]), "devise": a.get("currency", "EUR")}
            for a in pubs.get("data", []) if a.get("account_status", 1) == 1
        ],
    }


# --- Page Facebook : description, coordonnées, horaires, photo de couverture -------------------------

JOURS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
CHAMPS_PAGE = "name,link,about,description,phone,website,emails,hours,single_line_address,cover{source}"


async def facebook_lire_page(page_id: str, jeton_page: str) -> dict:
    """Ce que la Page affiche aujourd'hui, sous une forme simple pour l'interface."""
    p = await graph("GET", page_id, jeton_page, fields=CHAMPS_PAGE)
    return {
        "nom": p.get("name", ""), "lien": p.get("link", ""),
        "a_propos": p.get("about", ""), "description": p.get("description", ""),
        "telephone": p.get("phone", ""), "site": p.get("website", ""),
        "email": (p.get("emails") or [""])[0], "adresse": p.get("single_line_address", ""),
        "horaires": p.get("hours") or {}, "couverture": (p.get("cover") or {}).get("source", ""),
    }


def horaires_valides(horaires: dict[str, str]) -> dict[str, str]:
    """Clés de la Graph API : mon_1_open, mon_1_close… ; heures au format HH:MM."""
    propres = {}
    for cle, valeur in horaires.items():
        if not re.fullmatch(rf"({'|'.join(JOURS)})_[12]_(open|close)", cle):
            raise ErreurReseau(f"Horaire inconnu : {cle}")
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", valeur or ""):
            raise ErreurReseau("Les horaires s'écrivent sous la forme 09:00.")
        propres[cle] = valeur
    for jour in JOURS:
        for n in "12":
            if (f"{jour}_{n}_open" in propres) != (f"{jour}_{n}_close" in propres):
                raise ErreurReseau("Chaque jour ouvert a besoin d'une heure d'ouverture et de fermeture.")
    return propres


async def facebook_modifier_page(page_id: str, jeton_page: str, champs: dict) -> None:
    """Seuls les champs fournis changent ; une valeur vide efface le champ sur la Page."""
    corps: dict = {}
    for cle, graphe in (("a_propos", "about"), ("description", "description"), ("telephone", "phone"),
                        ("site", "website")):
        if champs.get(cle) is not None:
            corps[graphe] = champs[cle].strip()
    if champs.get("email") is not None:
        corps["emails"] = [champs["email"].strip()] if champs["email"].strip() else []
    if champs.get("horaires") is not None:
        corps["hours"] = horaires_valides(champs["horaires"])
    if corps:
        await graph("POST", page_id, jeton_page, **corps)
    if champs.get("couverture_url"):
        # La photo est d'abord déposée sans être publiée, puis choisie comme couverture.
        photo = await graph("POST", f"{page_id}/photos", jeton_page, url=champs["couverture_url"], published=False)
        await graph("POST", page_id, jeton_page, cover=photo["id"])


async def facebook_publier(page_id: str, jeton_page: str, texte: str, image_url: str | None) -> dict:
    if image_url:
        corps = await graph("POST", f"{page_id}/photos", jeton_page, url=image_url, message=texte)
        identifiant = corps.get("post_id") or corps["id"]
    else:
        identifiant = (await graph("POST", f"{page_id}/feed", jeton_page, message=texte))["id"]
    return {"id": identifiant, "lien": f"https://www.facebook.com/{identifiant}"}


async def instagram_publier(ig_id: str, jeton_page: str, texte: str, image_url: str | None) -> dict:
    """Instagram n'accepte pas de post sans image : l'image doit être en ligne (URL publique)."""
    if not image_url:
        raise ErreurReseau("Instagram : une image est obligatoire. Ajoutez l'adresse d'une photo en ligne.")
    conteneur = (await graph("POST", f"{ig_id}/media", jeton_page, image_url=image_url, caption=texte))["id"]
    # L'image est traitée par Instagram avant de pouvoir être publiée.
    for _ in range(10):
        etat = (await graph("GET", conteneur, jeton_page, fields="status_code")).get("status_code")
        if etat == "FINISHED":
            break
        if etat == "ERROR":
            raise ErreurReseau("Instagram n'a pas pu traiter l'image : vérifiez son adresse et son format (JPEG).")
        await asyncio.sleep(PAUSE_INSTAGRAM)
    media = (await graph("POST", f"{ig_id}/media_publish", jeton_page, creation_id=conteneur))["id"]
    lien = (await graph("GET", media, jeton_page, fields="permalink")).get("permalink", "")
    return {"id": media, "lien": lien}


async def meta_statistiques(donnees: dict) -> list[dict]:
    resultats = []
    jeton = donnees["page_jeton"]
    page = await graph("GET", donnees["page_id"], jeton, fields="name,followers_count,fan_count")
    posts = await graph("GET", f"{donnees['page_id']}/posts", jeton, limit=10,
                        fields="created_time,reactions.summary(true).limit(0),comments.summary(true).limit(0),shares")
    interactions = sum(
        (p.get("reactions", {}).get("summary", {}).get("total_count", 0)
         + p.get("comments", {}).get("summary", {}).get("total_count", 0)
         + p.get("shares", {}).get("count", 0))
        for p in posts.get("data", [])
    )
    resultats.append({"plateforme": "facebook", "compte": page.get("name", ""),
                      "abonnes": page.get("followers_count", page.get("fan_count", 0)),
                      "posts_recents": len(posts.get("data", [])), "interactions": interactions})
    if donnees.get("ig_id"):
        ig = await graph("GET", donnees["ig_id"], jeton, fields="username,followers_count,media_count")
        medias = await graph("GET", f"{donnees['ig_id']}/media", jeton, limit=10, fields="like_count,comments_count")
        resultats.append({"plateforme": "instagram", "compte": f"@{ig.get('username', '')}",
                          "abonnes": ig.get("followers_count", 0), "posts_recents": len(medias.get("data", [])),
                          "interactions": sum(m.get("like_count", 0) + m.get("comments_count", 0)
                                              for m in medias.get("data", []))})
    return resultats


async def meta_boite(donnees: dict) -> list[dict]:
    """Commentaires récents (Facebook, Instagram) et messages (Messenger, Instagram Direct)."""
    jeton, page_id, elements = donnees["page_jeton"], donnees["page_id"], []
    feed = await graph("GET", f"{page_id}/feed", jeton, limit=10,
                       fields="message,permalink_url,comments.order(reverse_chronological).limit(50){id,from,message,created_time}")
    for post in feed.get("data", []):
        for c in post.get("comments", {}).get("data", []):
            elements.append({"plateforme": "facebook", "type": "commentaire", "id": c["id"],
                             "auteur": c.get("from", {}).get("name", "Visiteur"), "texte": c.get("message", ""),
                             "date": c.get("created_time"), "contexte": (post.get("message") or "")[:80],
                             "lien": post.get("permalink_url")})
    if donnees.get("ig_id"):
        medias = await graph("GET", f"{donnees['ig_id']}/media", jeton, limit=10,
                             fields="caption,permalink,comments.limit(50){id,username,text,timestamp}")
        for m in medias.get("data", []):
            for c in m.get("comments", {}).get("data", []):
                elements.append({"plateforme": "instagram", "type": "commentaire", "id": c["id"],
                                 "auteur": f"@{c.get('username', '')}", "texte": c.get("text", ""),
                                 "date": c.get("timestamp"), "contexte": (m.get("caption") or "")[:80],
                                 "lien": m.get("permalink")})
    for canal in ("messenger", "instagram") if donnees.get("ig_id") else ("messenger",):
        conversations = await graph("GET", f"{page_id}/conversations", jeton, platform=canal, limit=25,
                                    fields="participants,messages.limit(1){message,from,created_time}")
        for conv in conversations.get("data", []):
            dernier = (conv.get("messages", {}).get("data") or [{}])[0]
            auteur = dernier.get("from", {})
            if auteur.get("id") in (page_id, donnees.get("ig_id")):
                continue  # Dernier message envoyé par l'entreprise : rien à répondre.
            elements.append({"plateforme": "facebook" if canal == "messenger" else "instagram", "type": "message",
                             "id": auteur.get("id", ""), "auteur": auteur.get("name") or auteur.get("username") or "Client",
                             "texte": dernier.get("message", ""), "date": dernier.get("created_time"),
                             "contexte": "Message privé", "lien": None})
    return elements


async def meta_repondre(donnees: dict, plateforme: str, type_: str, cible: str, texte: str) -> None:
    jeton = donnees["page_jeton"]
    if type_ == "message":
        # Réponse dans la fenêtre de 24 h autorisée par Meta après le message du client.
        await graph("POST", f"{donnees['page_id']}/messages", jeton, recipient={"id": cible},
                    messaging_type="RESPONSE", message={"text": texte})
    elif plateforme == "instagram":
        await graph("POST", f"{cible}/replies", jeton, message=texte)
    else:
        await graph("POST", f"{cible}/comments", jeton, message=texte)


async def meta_envoyer_image(compte: str, jeton: str, image: bytes) -> str:
    """Dépose une image dans la bibliothèque du compte publicitaire ; renvoie son empreinte (image_hash)."""
    import base64

    images = (await graph("POST", f"{compte}/adimages", jeton, bytes=base64.b64encode(image).decode())).get("images") or {}
    empreinte = next((v.get("hash") for v in images.values() if v.get("hash")), None)
    if not empreinte:
        raise ErreurReseau("Meta n'a pas accepté l'image de la publicité.")
    return empreinte


async def meta_creer_campagne(donnees: dict, jeton: str, plan: dict, marque: str, fin: datetime | None = None,
                              image: bytes | None = None) -> str:
    """Campagne Trafic EN PAUSE : campagne, ensemble de publicités, création et publicité."""
    compte = donnees["ad_account"]
    nom = f"{plan['nom'][:80]} · Simplmarket {datetime.now():%d/%m %H:%M}"
    campagne = (await graph("POST", f"{compte}/campaigns", jeton, name=nom, objective="OUTCOME_TRAFFIC",
                            status="PAUSED", special_ad_categories=[], is_adset_budget_sharing_enabled=False))["id"]
    ensemble = (await graph(
        "POST", f"{compte}/adsets", jeton, name=f"Ensemble · {nom}", campaign_id=campagne, status="PAUSED",
        # Budget quotidien en centimes de la devise du compte.
        daily_budget=max(100, round(plan["budget_quotidien_eur"] * 100)),
        billing_event="IMPRESSIONS", optimization_goal="LINK_CLICKS", bid_strategy="LOWEST_COST_WITHOUT_CAP",
        targeting={"geo_locations": {"countries": [settings().pays_ciblage]}, "age_min": 18,
                   "targeting_automation": {"advantage_audience": 0}},
        # Obligatoire pour les publicités diffusées dans l'Union européenne (DSA).
        dsa_beneficiary=marque, dsa_payor=marque,
        # Durée choisie par le client : la diffusion s'arrête d'elle-même.
        **({"end_time": fin.isoformat()} if fin else {}),
    ))["id"]
    lien = {"link": plan["url_finale"], "message": plan["descriptions"][0], "name": plan["titres"][0],
            "description": plan["descriptions"][-1],
            "call_to_action": {"type": "LEARN_MORE", "value": {"link": plan["url_finale"]}}}
    if image:
        # Photo fournie par le client : la publicité la montre avec le texte du post.
        lien["image_hash"] = await meta_envoyer_image(compte, jeton, image)
    creation = (await graph("POST", f"{compte}/adcreatives", jeton, name=f"Création · {nom}", object_story_spec={
        "page_id": donnees["page_id"], "link_data": lien,
    }))["id"]
    await graph("POST", f"{compte}/ads", jeton, name=f"Publicité · {nom}", adset_id=ensemble,
                creative={"creative_id": creation}, status="PAUSED")
    return campagne


async def meta_depenses_par_mois(jeton: str, campagne: str) -> dict[str, float]:
    """Dépense réelle d'une campagne, mois par mois depuis son lancement ({"2026-11": 12.5, …})."""
    lignes = (await graph("GET", f"{campagne}/insights", jeton, fields="spend", date_preset="maximum",
                          time_increment="monthly")).get("data") or []
    depenses: dict[str, float] = {}
    for ligne in lignes:
        mois = (ligne.get("date_start") or "")[:7]
        if mois:
            depenses[mois] = depenses.get(mois, 0.0) + float(ligne.get("spend") or 0)
    return depenses


def lien_paiement(plateforme: str, donnees: dict) -> str:
    """Page où le client règle ses publicités chez la régie (moyen de paiement du compte publicitaire)."""
    if plateforme == "meta":
        compte = re.sub(r"^act_", "", donnees.get("ad_account", ""))
        return (f"https://business.facebook.com/billing_hub/payment_settings/?asset_id={compte}" if compte
                else "https://business.facebook.com/billing_hub/payment_settings/")
    if plateforme == "google":
        return "https://ads.google.com/aw/billing/summary"
    if plateforme == "linkedin":
        compte = donnees.get("ad_account", "").rsplit(":", 1)[-1]
        return f"https://www.linkedin.com/campaignmanager/accounts/{compte}/billing" if compte else ""
    return ""


async def meta_metriques(jeton: str, campagne: str) -> dict:
    etat = await graph("GET", campagne, jeton, fields="status")
    stats = (await graph("GET", f"{campagne}/insights", jeton, fields="spend,impressions,clicks",
                         date_preset="last_30d")).get("data") or [{}]
    return {"statut": etat.get("status", ""), "impressions": int(stats[0].get("impressions", 0)),
            "clics": int(stats[0].get("clicks", 0)), "cout": float(stats[0].get("spend", 0))}


# --- LinkedIn : API Marketing --------------------------------------------------------------------


def _entetes_linkedin(jeton: str) -> dict:
    return {"Authorization": f"Bearer {jeton}", "LinkedIn-Version": settings().linkedin_api_version,
            "X-Restli-Protocol-Version": "2.0.0"}


async def linkedin(methode: str, chemin: str, jeton: str, json: dict | None = None, params: str = "") -> httpx.Response:
    url = f"https://api.linkedin.com/rest/{chemin.lstrip('/')}" + (f"?{params}" if params else "")
    return await _appel(methode, url, "LinkedIn", headers=_entetes_linkedin(jeton), json=json)


def linkedin_url_autorisation(etat: str) -> str:
    r = settings()
    return "https://www.linkedin.com/oauth/v2/authorization?" + urlencode({
        "response_type": "code", "client_id": r.linkedin_client_id, "redirect_uri": r.linkedin_redirect_uri,
        "state": etat, "scope": PORTEES_LINKEDIN,
    })


async def linkedin_echanger_code(code: str) -> dict:
    r = settings()
    jetons = (await _appel("POST", "https://www.linkedin.com/oauth/v2/accessToken", "LinkedIn", data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": r.linkedin_redirect_uri,
        "client_id": r.linkedin_client_id, "client_secret": r.linkedin_client_secret,
    })).json()
    return {"jeton": jetons["access_token"], "expire_dans": jetons.get("expires_in"), "compte": ""}


async def linkedin_comptes(jeton: str) -> dict:
    acl = (await linkedin("GET", "organizationAcls", jeton,
                          params="q=roleAssignee&role=ADMINISTRATOR&state=APPROVED")).json()
    organisations = []
    for e in acl.get("elements", []):
        urn = e["organization"]
        detail = (await linkedin("GET", f"organizations/{urn.rsplit(':', 1)[-1]}", jeton)).json()
        organisations.append({"id": urn, "nom": detail.get("localizedName", urn)})
    comptes = (await linkedin("GET", "adAccountUsers", jeton, params="q=authenticatedUser")).json()
    return {
        "organisations": organisations,
        "comptes_pub": [{"id": e["account"], "nom": e["account"].rsplit(":", 1)[-1]} for e in comptes.get("elements", [])],
    }


async def linkedin_publier(organisation: str, jeton: str, texte: str) -> dict:
    reponse = await linkedin("POST", "posts", jeton, json={
        "author": organisation, "commentary": texte, "visibility": "PUBLIC",
        "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
        "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False,
    })
    urn = reponse.headers.get("x-restli-id", "")
    return {"id": urn, "lien": f"https://www.linkedin.com/feed/update/{urn}" if urn else ""}


async def linkedin_statistiques(donnees: dict, jeton: str) -> list[dict]:
    urn = donnees["organisation"]
    abonnes = (await linkedin("GET", f"networkSizes/{quote(urn, safe='')}", jeton,
                              params="edgeType=COMPANY_FOLLOWED_BY_MEMBER")).json().get("firstDegreeSize", 0)
    partages = (await linkedin("GET", "organizationalEntityShareStatistics", jeton,
                               params=f"q=organizationalEntity&organizationalEntity={quote(urn, safe='')}")).json()
    total = ((partages.get("elements") or [{}])[0]).get("totalShareStatistics", {})
    return [{"plateforme": "linkedin", "compte": donnees.get("organisation_nom", ""), "abonnes": abonnes,
             "posts_recents": None,
             "interactions": total.get("likeCount", 0) + total.get("commentCount", 0) + total.get("shareCount", 0)}]


async def linkedin_boite(donnees: dict, jeton: str) -> list[dict]:
    urn, elements = donnees["organisation"], []
    posts = (await linkedin("GET", "posts", jeton, params=f"q=author&author={quote(urn, safe='')}&count=10")).json()
    for post in posts.get("elements", []):
        commentaires = (await linkedin("GET", f"socialActions/{quote(post['id'], safe='')}/comments", jeton)).json()
        for c in commentaires.get("elements", []):
            if c.get("actor") == urn:
                continue
            elements.append({"plateforme": "linkedin", "type": "commentaire",
                             "id": f"{post['id']}|{c.get('$URN') or c.get('commentUrn') or c.get('id')}",
                             "auteur": "Membre LinkedIn", "texte": c.get("message", {}).get("text", ""),
                             "date": datetime.fromtimestamp(c.get("created", {}).get("time", 0) / 1000, timezone.utc).isoformat(),
                             "contexte": (post.get("commentary") or "")[:80], "lien": None})
    return elements


async def linkedin_repondre(donnees: dict, jeton: str, cible: str, texte: str) -> None:
    post, commentaire = cible.split("|", 1)
    await linkedin("POST", f"socialActions/{quote(post, safe='')}/comments", jeton, json={
        "actor": donnees["organisation"], "object": post, "parentComment": commentaire, "message": {"text": texte},
    })


async def linkedin_creer_campagne(donnees: dict, jeton: str, plan: dict) -> str:
    """Groupe de campagnes et campagne en BROUILLON : le visuel se choisit ensuite dans Campaign Manager."""
    compte = donnees["ad_account"]
    identifiant = compte.rsplit(":", 1)[-1]
    devise = (await linkedin("GET", f"adAccounts/{identifiant}", jeton)).json().get("currency", "EUR")
    nom = f"{plan['nom'][:80]} · Simplmarket {datetime.now():%d/%m %H:%M}"
    reponse = await linkedin("POST", f"adAccounts/{identifiant}/adCampaignGroups", jeton, json={
        "account": compte, "name": nom, "status": "DRAFT", "runSchedule": {"start": int(time.time() * 1000)},
    })
    groupe = reponse.headers.get("x-restli-id", "")
    pays = settings().pays_ciblage
    reponse = await linkedin("POST", f"adAccounts/{identifiant}/adCampaigns", jeton, json={
        "account": compte, "campaignGroup": f"urn:li:sponsoredCampaignGroup:{groupe}", "name": nom,
        "type": "SPONSORED_UPDATES", "objectiveType": "WEBSITE_VISIT", "costType": "CPM", "status": "DRAFT",
        "dailyBudget": {"amount": f"{plan['budget_quotidien_eur']:.2f}", "currencyCode": devise},
        "unitCost": {"amount": "10.00", "currencyCode": devise}, "offsiteDeliveryEnabled": False,
        "locale": {"country": pays, "language": "fr"}, "politicalIntent": "NOT_POLITICAL",
        "targetingCriteria": {"include": {"and": [
            {"or": {"urn:li:adTargetingFacet:locations": [GEO_LINKEDIN.get(pays, GEO_LINKEDIN["FR"])]}}]}},
    })
    return f"urn:li:sponsoredCampaign:{reponse.headers.get('x-restli-id', '')}"


def lien_campagne(plateforme: str, ressource: str, donnees: dict) -> str:
    if plateforme == "meta":
        compte = re.sub(r"^act_", "", donnees.get("ad_account", ""))
        return f"https://adsmanager.facebook.com/adsmanager/manage/campaigns?act={compte}&selected_campaign_ids={ressource}"
    if plateforme == "linkedin":
        compte = donnees.get("ad_account", "").rsplit(":", 1)[-1]
        return f"https://www.linkedin.com/campaignmanager/accounts/{compte}/campaigns/{ressource.rsplit(':', 1)[-1]}"
    return ""


# --- TikTok : Login Kit, Content Posting API et Display API ---------------------------------------

TIKTOK = "https://open.tiktokapis.com/v2"
PORTEES_TIKTOK = "user.info.basic,user.info.stats,video.list,video.upload,video.publish"
# Vérifications du traitement d'un post par TikTok, espacées de PAUSE_TIKTOK secondes.
PAUSE_TIKTOK = 3.0
ESSAIS_TIKTOK = 20


def tiktok_url_autorisation(etat: str) -> str:
    r = settings()
    return "https://www.tiktok.com/v2/auth/authorize/?" + urlencode({
        "client_key": r.tiktok_client_key, "scope": PORTEES_TIKTOK, "response_type": "code",
        "redirect_uri": r.tiktok_redirect_uri, "state": etat,
    })


def _corps_tiktok(reponse: httpx.Response) -> dict:
    """TikTok renvoie parfois ses erreurs avec un statut 200 : error.code vaut « ok » quand tout va bien."""
    corps = reponse.json()
    erreur = corps.get("error") or {}
    if isinstance(erreur, dict) and erreur.get("code") not in (None, "ok"):
        if erreur.get("code") in ("access_token_invalid", "scope_not_authorized"):
            raise ErreurReseau("La connexion TikTok n'est plus valable : reconnectez le compte dans l'onglet Connecteurs.")
        raise ErreurReseau(f"TikTok : {erreur.get('message') or erreur.get('code')}")
    return corps


async def _jetons_tiktok(donnees: dict) -> dict:
    r = settings()
    corps = (await _appel("POST", f"{TIKTOK}/oauth/token/", "TikTok", data={
        "client_key": r.tiktok_client_key, "client_secret": r.tiktok_client_secret, **donnees,
    })).json()
    if "access_token" not in corps:
        raise ErreurReseau(f"TikTok : {corps.get('error_description') or corps.get('error') or 'connexion refusée'}")
    return corps


async def tiktok(methode: str, chemin: str, jeton: str, json: dict | None = None, params: dict | None = None) -> dict:
    reponse = await _appel(methode, f"{TIKTOK}/{chemin.lstrip('/')}", "TikTok", params=params, json=json,
                           headers={"Authorization": f"Bearer {jeton}"})
    return _corps_tiktok(reponse)


async def tiktok_echanger_code(code: str) -> dict:
    """Jeton d'accès (24 h) et jeton de rafraîchissement (environ un an), gardés ensemble."""
    jetons = await _jetons_tiktok({"code": code, "grant_type": "authorization_code",
                                   "redirect_uri": settings().tiktok_redirect_uri})
    profil = await tiktok("GET", "user/info/", jetons["access_token"], params={"fields": "display_name"})
    return {"jeton": jetons["access_token"], "expire_dans": jetons.get("expires_in"),
            "compte": profil.get("data", {}).get("user", {}).get("display_name", ""),
            "rafraichissement": jetons.get("refresh_token"), "rafraichissement_dans": jetons.get("refresh_expires_in")}


async def tiktok_rafraichir(rafraichissement: str) -> dict:
    jetons = await _jetons_tiktok({"grant_type": "refresh_token", "refresh_token": rafraichissement})
    return {"jeton": jetons["access_token"], "expire_dans": jetons.get("expires_in"),
            "rafraichissement": jetons.get("refresh_token", rafraichissement)}


def _est_video(url: str) -> bool:
    return bool(re.search(r"\.(mp4|mov|webm)(\?|$)", url, re.I))


async def tiktok_publier(jeton: str, texte: str, media_url: str | None, direct: bool) -> dict:
    """Publie une vidéo ou une photo (TikTok n'accepte pas de post sans image ni vidéo).

    Brouillon (par défaut) : le post arrive dans l'appli TikTok du client, qui le publie lui-même.
    Direct : publication immédiate ; tant que TikTok n'a pas validé l'application, elle reste privée.
    """
    if not media_url:
        raise ErreurReseau("TikTok : une vidéo ou une photo est obligatoire. Ajoutez l'adresse d'un fichier en ligne.")
    infos = {}
    if direct:
        options = (await tiktok("POST", "post/publish/creator_info/query/", jeton, json={})).get("data", {})
        niveaux = options.get("privacy_level_options") or ["SELF_ONLY"]
        infos = {"privacy_level": "PUBLIC_TO_EVERYONE" if "PUBLIC_TO_EVERYONE" in niveaux else niveaux[0],
                 "disable_comment": False}
    if _est_video(media_url):
        source = {"source": "PULL_FROM_URL", "video_url": media_url}
        if direct:
            corps = {"post_info": {**infos, "title": texte[:2200]}, "source_info": source}
            reponse = await tiktok("POST", "post/publish/video/init/", jeton, json=corps)
        else:
            reponse = await tiktok("POST", "post/publish/inbox/video/init/", jeton, json={"source_info": source})
    else:
        reponse = await tiktok("POST", "post/publish/content/init/", jeton, json={
            "media_type": "PHOTO", "post_mode": "DIRECT_POST" if direct else "MEDIA_UPLOAD",
            "post_info": {**infos, "title": texte[:90], "description": texte[:4000], "auto_add_music": True},
            "source_info": {"source": "PULL_FROM_URL", "photo_cover_index": 0, "photo_images": [media_url]},
        })
    publication = reponse["data"]["publish_id"]
    for _ in range(ESSAIS_TIKTOK):
        etat = (await tiktok("POST", "post/publish/status/fetch/", jeton, json={"publish_id": publication}))["data"]
        if etat.get("status") == "FAILED":
            raise ErreurReseau(f"TikTok n'a pas pu traiter le fichier ({etat.get('fail_reason', 'raison inconnue')}). "
                               "Vérifiez que son adresse est en ligne et que son domaine est validé chez TikTok.")
        if etat.get("status") == "SEND_TO_USER_INBOX":
            return {"id": publication, "lien": "", "brouillon": True}
        if etat.get("status") == "PUBLISH_COMPLETE":
            ids = etat.get("publicaly_available_post_id") or []
            return {"id": publication, "lien": f"https://www.tiktok.com/video/{ids[0]}" if ids else "", "brouillon": False}
        await asyncio.sleep(PAUSE_TIKTOK)
    raise ErreurReseau("TikTok met plus de temps que prévu à traiter le post : vérifiez dans l'appli TikTok.")


async def tiktok_statistiques(jeton: str) -> list[dict]:
    profil = (await tiktok("GET", "user/info/", jeton, params={
        "fields": "display_name,follower_count,likes_count,video_count"})).get("data", {}).get("user", {})
    return [{"plateforme": "tiktok", "compte": profil.get("display_name", ""), "abonnes": profil.get("follower_count", 0),
             "posts_recents": profil.get("video_count"), "interactions": profil.get("likes_count", 0)}]
