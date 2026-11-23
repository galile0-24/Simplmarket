"""Appels aux modèles, ou simulation (gratuite) pour les tests et la démo cloud.

GENERATEUR choisit le modèle principal : Claude ou Gemini. Les autres sont les remplaçants : on peut les faire
jouer à un poste, et ils entrent automatiquement si le titulaire échoue.
"""
import asyncio
import base64
import contextvars
import json
import logging
import re
from collections.abc import Awaitable, Callable

import anthropic
import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types

from .agents import AGENTS
from .config import settings
from .consommation import Appel, noter
from .credits import autorise

# Modèles qui acceptent le repli automatique côté serveur en cas de refus.
MODELES_AVEC_REPLI = {"claude-opus-5-5", "claude-opus-5", "claude-fable-5-1", "claude-sonnet-5-5"}

OUTILS_SERVEUR = {
    "web_search": {"type": "web_search_20260209", "name": "web_search", "max_uses": 5},
    "web_fetch": {"type": "web_fetch_20260209", "name": "web_fetch", "max_uses": 3},
}
# Les variantes à filtrage dynamique ne sont pas disponibles sur Haiku : versions de base.
OUTILS_SERVEUR_BASE = {
    "web_search": {"type": "web_search_20250305", "name": "web_search", "max_uses": 5},
    "web_fetch": {"type": "web_fetch_20250910", "name": "web_fetch", "max_uses": 3},
}

# Outils de Gemini : recherche Google et lecture d'URL.
OUTILS_GEMINI = {
    "web_search": genai_types.Tool(google_search=genai_types.GoogleSearch()),
    "web_fetch": genai_types.Tool(url_context=genai_types.UrlContext()),
}
# Consigne ajoutée quand un agent devrait chercher sur le web et que RECHERCHE_WEB est désactivé.
SANS_RECHERCHE = (
    "\n\nImportant : tu n'as pas accès à la recherche web pour cette demande. N'invente aucune source, aucun lien, "
    "aucun chiffre récent ni aucun fait daté. Appuie-toi sur tes connaissances générales, indique-le clairement "
    "dans le livrable et signale ce qui reste à vérifier."
)
AVIS_SANS_RECHERCHE = "> ⚠️ Rédigé sans recherche web : les faits, chiffres et annonces sont à vérifier.\n\n"
TITRE_SOURCES = "\n\n## Sources\n"
# Au-delà, la tâche est retentée.
DELAI_GEMINI_MS = 180_000
# Gemini signale un refus par ces raisons d'arrêt, avec une réponse vide.
ARRETS_REFUS_GEMINI = {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "IMAGE_SAFETY", "OTHER"}

# Un tour d'outils serveur trop long est mis en pause par l'API : on le relance au plus ce nombre de fois.
MAX_REPRISES_PAUSE = 5


class ErreurDefinitive(Exception):
    """Erreur qu'il est inutile de retenter (requête refusée, clé invalide…)."""


class ErreurTemporaire(Exception):
    """Erreur passagère (limite de débit, service surchargé) : la tâche sera retentée."""


log = logging.getLogger(__name__)

# Images jointes à la mission en cours (JPEG), posées par le worker : seul l'expert du poste les reçoit.
IMAGES: contextvars.ContextVar[tuple[bytes, ...]] = contextvars.ContextVar("images", default=())


def _base64(image: bytes) -> str:
    return base64.b64encode(image).decode()


def simule() -> bool:
    return settings().generateur == "simule"


# Le titulaire, puis les remplaçants dans l'ordre où ils entrent en jeu.
FOURNISSEURS = {"claude": "Claude", "deepseek": "DeepSeek", "gemini": "Gemini", "openai": "GPT"}

# Réglages de chaque fournisseur : clé et modèle.
REGLAGES = {
    "claude": ("anthropic_api_key", "modele"),
    "deepseek": ("deepseek_api_key", "modele_deepseek"),
    "gemini": ("gemini_api_key", "modele_gemini"),
    "openai": ("openai_api_key", "modele_openai"),
}
# Remplaçants joués par une API compatible OpenAI.
COMPATIBLES = {"deepseek": "https://api.deepseek.com", "openai": "https://api.openai.com/v1"}


def disponible(fournisseur: str) -> bool:
    """Un remplaçant sans clé reste sur le banc (en mode simulé, tout le monde peut jouer)."""
    if simule() or (fournisseur == "claude" and settings().generateur == "claude"):
        return True
    return bool(getattr(settings(), REGLAGES[fournisseur][0]))


def modele_de(fournisseur: str) -> str:
    return getattr(settings(), REGLAGES[fournisseur][1])


async def appeler_compatible(
    fournisseur: str, system: str, contenu: str, schema: dict | None = None, images: tuple[bytes, ...] = ()
) -> str:
    """Appel à un remplaçant par l'API Chat Completions. Pas d'outils serveur : pas de recherche web."""
    adresse = COMPATIBLES[fournisseur]
    reglage_cle = REGLAGES[fournisseur][0]
    nom = FOURNISSEURS[fournisseur]
    if schema:
        contenu += (
            "\n\nRéponds uniquement avec un objet JSON conforme à ce schéma, sans texte autour : "
            + json.dumps(schema, ensure_ascii=False)
        )
    message: str | list = contenu
    if images and fournisseur == "deepseek":
        # DeepSeek ne lit pas les images : il travaille sans, et le dit.
        message = contenu + "\n\nLe client a joint des images que tu ne peux pas voir : signale-le dans ta réponse."
    elif images:
        message = [
            *({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{_base64(i)}"}} for i in images),
            {"type": "text", "text": contenu},
        ]
    try:
        async with httpx.AsyncClient(timeout=300) as client:
            reponse = await client.post(
                f"{adresse}/chat/completions",
                headers={"Authorization": f"Bearer {getattr(settings(), reglage_cle)}"},
                json={
                    "model": modele_de(fournisseur),
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": message}],
                },
            )
    except httpx.HTTPError as e:
        raise ErreurTemporaire(f"{nom} injoignable : {e}") from e
    if reponse.status_code in (408, 429) or reponse.status_code >= 500:
        raise ErreurTemporaire(f"API {nom} ({reponse.status_code}) : {reponse.text[:300]}")
    if reponse.status_code >= 400:
        raise ErreurDefinitive(f"API {nom} ({reponse.status_code}) : {reponse.text[:300]}")
    corps = reponse.json()
    usage = corps.get("usage") or {}
    noter(Appel(fournisseur, corps.get("model") or modele_de(fournisseur),
                usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)))
    texte = (corps["choices"][0]["message"]["content"] or "").strip()
    if schema:
        objet = re.search(r"\{.*\}", texte, re.S)
        texte = objet.group(0) if objet else texte
    return texte


async def jouer(
    titulaire: str,
    system: str,
    contenu: str,
    simulation: Callable[[], Awaitable[str]],
    outils: tuple[str, ...] = (),
    effort: str | None = None,
    schema: dict | None = None,
    images: tuple[bytes, ...] = (),
) -> tuple[str, str]:
    """Fait jouer le titulaire du poste ; s'il échoue, les remplaçants disponibles entrent un par un.

    Renvoie (texte, fournisseur qui a joué). Si tout le monde échoue, l'erreur du dernier est levée.
    """
    # Seuls les modèles qui ont encore du crédit jouent (le titulaire passe son tour s'il n'en a plus).
    # Sans choix du client, le poste revient à Claude : en mode Gemini, c'est Gemini qui le prend.
    if titulaire == "claude" and settings().generateur == "gemini":
        titulaire = "gemini"
    ordre = [f for f in (titulaire, *(f for f in FOURNISSEURS if f != titulaire and disponible(f))) if autorise(f)]
    if not ordre:
        raise ErreurDefinitive("Plus de crédit sur aucun modèle : rechargez dans l'onglet Crédits.")
    if ordre[0] != titulaire:
        log.info("%s n'a plus de crédit : %s prend le relais", FOURNISSEURS[titulaire], FOURNISSEURS[ordre[0]])
    erreur: Exception | None = None
    for fournisseur in ordre:
        try:
            avec_images = {"images": images} if images else {}
            if simule():
                if fournisseur == settings().panne_simulee:
                    raise ErreurTemporaire(f"{FOURNISSEURS[fournisseur]} : panne simulée")
                return await simulation(), fournisseur
            if fournisseur == "claude":
                return await appeler_claude(system, contenu, outils, effort, schema, **avec_images), fournisseur
            if fournisseur == "gemini":
                if not disponible("gemini"):
                    raise ErreurDefinitive("Gemini : aucune clé d'API configurée")
                texte = await appeler_modele(
                    system=system, contenu=contenu, outils=outils, effort=effort, schema=schema, **avec_images
                )
                return texte, fournisseur
            if not disponible(fournisseur):
                raise ErreurDefinitive(f"{FOURNISSEURS[fournisseur]} : aucune clé d'API configurée")
            consigne = system
            if outils:
                consigne += " Tu n'as pas accès au web : signale clairement les informations à vérifier."
            return await appeler_compatible(fournisseur, consigne, contenu, schema, **avec_images), fournisseur
        except (ErreurTemporaire, ErreurDefinitive) as e:
            log.warning("%s sort sur erreur (%s), entrée du remplaçant suivant", FOURNISSEURS[fournisseur], e)
            erreur = e
    raise erreur  # type: ignore[misc]


async def appeler_principal(
    system: str,
    contenu: str,
    outils: tuple[str, ...] = (),
    effort: str | None = None,
    schema: dict | None = None,
) -> str:
    """Appel direct au modèle principal (analyse du site, aperçus, équipe de la semaine)."""
    if settings().generateur == "gemini":
        return await appeler_modele(system=system, contenu=contenu, outils=outils, effort=effort, schema=schema)
    return await appeler_claude(system, contenu, outils, effort, schema)


async def appeler_modele(
    system: str,
    contenu: str,
    outils: tuple[str, ...] = (),
    effort: str | None = None,
    schema: dict | None = None,
    images: tuple[bytes, ...] = (),
) -> str:
    """Point d'entrée vers Gemini (remplacé par un faux dans les tests)."""
    return await appeler_gemini(system, contenu, outils, effort, schema, images)


async def appeler_gemini(
    system: str,
    contenu: str,
    outils: tuple[str, ...] = (),
    effort: str | None = None,
    schema: dict | None = None,
    images: tuple[bytes, ...] = (),
) -> str:
    reglages = settings()
    if "web_search" in outils and not reglages.recherche_web:
        outils = tuple(nom for nom in outils if nom != "web_search")
        system += SANS_RECHERCHE
        if outils:
            system += " Tu peux en revanche lire les pages dont l'URL figure dans la demande : fais-le."
    # Sans demande explicite, le modèle répond souvent de mémoire au lieu de lire la page.
    urls = [url.rstrip(".,;:!?") for url in re.findall(r"https?://[^\s)\]>\"']+", contenu)] if "web_fetch" in outils else []
    if urls:
        contenu += (
            "\n\nAvant de répondre, lis ces pages avec ton outil de lecture d'URL : " + ", ".join(urls)
            + ". Base ton analyse sur leur contenu réel et cite ce que tu y as lu."
        )
    config = genai_types.GenerateContentConfig(
        system_instruction=system,
        max_output_tokens=16000,
        tools=[OUTILS_GEMINI[nom] for nom in outils] or None,
    )
    # Le niveau de réflexion n'existe qu'à partir de Gemini 3 : les modèles 2.x la règlent eux-mêmes.
    if not reglages.modele_gemini.startswith("gemini-2"):
        config.thinking_config = genai_types.ThinkingConfig(thinking_level=effort or reglages.effort)
    if schema:
        config.response_mime_type = "application/json"
        config.response_json_schema = schema
    contenus: str | list = contenu
    if images:
        contenus = [*(genai_types.Part.from_bytes(data=i, mime_type="image/jpeg") for i in images), contenu]

    client = genai.Client(
        api_key=reglages.gemini_api_key or None,
        http_options=genai_types.HttpOptions(timeout=DELAI_GEMINI_MS),
    )
    try:
        async with client.aio as session:
            reponse = await session.models.generate_content(
                model=reglages.modele_gemini, contents=contenus, config=config
            )
    except genai_errors.ServerError as e:
        raise ErreurTemporaire(str(e)) from e
    except genai_errors.ClientError as e:
        if e.code in (408, 429):
            raise ErreurTemporaire(str(e)) from e
        log.warning("API Gemini (%s) : %s", e.code, e.message)
        raise ErreurDefinitive(f"Le modèle n'a pas pu traiter cette demande (erreur {e.code}).") from e
    except httpx.HTTPError as e:
        raise ErreurTemporaire(str(e)) from e

    # La réflexion est facturée comme de la sortie.
    usage = getattr(reponse, "usage_metadata", None)
    noter(Appel(
        "gemini", getattr(reponse, "model_version", None) or reglages.modele_gemini,
        getattr(usage, "prompt_token_count", 0) or 0,
        (getattr(usage, "candidates_token_count", 0) or 0) + (getattr(usage, "thoughts_token_count", 0) or 0),
    ))
    candidat = reponse.candidates[0] if reponse.candidates else None
    texte = (reponse.text or "").strip()
    if not texte:
        raison = candidat.finish_reason.name if candidat and candidat.finish_reason else "BLOCAGE"
        if raison == "BLOCAGE" or raison in ARRETS_REFUS_GEMINI:
            raise ErreurDefinitive("Le modèle a refusé cette demande.")
        raise ErreurTemporaire(f"Réponse vide de Gemini ({raison})")
    return texte + _sources_gemini(candidat)


def _sources_gemini(candidat) -> str:
    """Les pages réellement consultées : les URL écrites par le modèle dans son texte ne sont pas garanties."""
    metadonnees = candidat.grounding_metadata if candidat else None
    morceaux = (metadonnees.grounding_chunks if metadonnees else None) or []
    liens = {m.web.uri: m.web.title or m.web.uri for m in morceaux if m.web and m.web.uri}
    # Google ne renvoie pas toujours les morceaux ci-dessus : l'état de récupération des URL est plus fiable.
    pages = candidat.url_context_metadata if candidat else None
    for page in (pages.url_metadata if pages else None) or []:
        lue = page.url_retrieval_status == genai_types.UrlRetrievalStatus.URL_RETRIEVAL_STATUS_SUCCESS
        liens.setdefault(page.retrieved_url, page.retrieved_url if lue else f"{page.retrieved_url} (page non lue)")
    if not liens:
        return ""
    lignes = "\n".join(f"- [{titre}]({uri})" for uri, titre in liens.items())
    return f"{TITRE_SOURCES}{lignes}"


async def appeler_claude(
    system: str,
    contenu: str,
    outils: tuple[str, ...] = (),
    effort: str | None = None,
    schema: dict | None = None,
    images: tuple[bytes, ...] = (),
) -> str:
    reglages = settings()
    client = anthropic.AsyncAnthropic(api_key=reglages.anthropic_api_key or None)
    options: dict = {}
    if reglages.modele in MODELES_AVEC_REPLI:
        options = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    if outils:
        catalogue = OUTILS_SERVEUR_BASE if "haiku" in reglages.modele else OUTILS_SERVEUR
        options["tools"] = [catalogue[nom] for nom in outils]
    config_sortie: dict = {"effort": effort or reglages.effort}
    if schema:
        config_sortie["format"] = {"type": "json_schema", "schema": schema}

    corps: str | list = contenu
    if images:
        corps = [
            *({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": _base64(i)}}
              for i in images),
            {"type": "text", "text": contenu},
        ]
    messages: list = [{"role": "user", "content": corps}]
    try:
        for _ in range(MAX_REPRISES_PAUSE + 1):
            reponse = await client.beta.messages.create(
                model=reglages.modele,
                max_tokens=16000,
                output_config=config_sortie,
                system=system,
                messages=messages,
                **options,
            )
            # Chaque reprise après une pause est un appel facturé : on les note toutes.
            usage = reponse.usage
            outils_serveur = usage.server_tool_use
            noter(Appel(
                "claude",
                reponse.model,
                usage.input_tokens + (usage.cache_creation_input_tokens or 0),
                usage.output_tokens,
                usage.cache_read_input_tokens or 0,
                outils_serveur.web_search_requests if outils_serveur else 0,
            ))
            if reponse.stop_reason != "pause_turn":
                break
            messages = [*messages, {"role": "assistant", "content": reponse.content}]
    except (
        anthropic.RateLimitError,
        anthropic.OverloadedError,
        anthropic.ServiceUnavailableError,
        anthropic.InternalServerError,
        anthropic.APIConnectionError,
    ) as e:
        raise ErreurTemporaire(str(e)) from e
    except anthropic.APIStatusError as e:
        raise ErreurDefinitive(f"API Claude ({e.status_code}) : {e.message}") from e

    if reponse.stop_reason == "refusal":
        raise ErreurDefinitive("Le modèle a refusé cette demande.")
    # Avec des outils, le texte écrit avant les recherches (« Je vais chercher… ») n'est pas la réponse :
    # on garde le texte qui suit le dernier bloc d'outil.
    blocs = list(reponse.content)
    dernier_outil = max((i for i, b in enumerate(blocs) if b.type != "text"), default=-1)
    texte = "".join(b.text for b in blocs[dernier_outil + 1 :] if b.type == "text").strip()
    return texte or "".join(b.text for b in blocs if b.type == "text").strip()


# --- Superviseur -------------------------------------------------------------------------------

SCHEMA_ROUTAGE = {
    "type": "object",
    "properties": {
        "agent": {"type": "string", "enum": list(AGENTS)},
        "raison": {"type": "string"},
    },
    "required": ["agent", "raison"],
    "additionalProperties": False,
}


async def choisir_agent(demande: str, historique: str, titulaire: str = "claude") -> tuple[str, str, str]:
    """Renvoie (clé de l'agent, raison du choix, fournisseur qui a joué)."""

    async def simulation() -> str:
        await asyncio.sleep(settings().duree_etape_simulee / 3)
        texte = demande.lower()
        scores = {cle: sum(mot in texte for mot in a.mots_cles) for cle, a in AGENTS.items()}
        cle = max(scores, key=scores.get) if max(scores.values()) else "contenu"
        raison = f"Mots-clés de la demande proches du périmètre de l'{AGENTS[cle].nom}."
        return json.dumps({"agent": cle, "raison": raison})

    catalogue = "\n".join(f"- {cle} : {a.description}" for cle, a in AGENTS.items())
    reponse, fournisseur = await jouer(
        titulaire,
        simulation=simulation,
        system="Tu es le superviseur d'une agence marketing. Tu confies chaque demande à l'agent le plus adapté.",
        contenu=(
            f"Agents disponibles :\n{catalogue}\n\n"
            + (f"Échanges précédents de la conversation :\n{historique}\n\n" if historique else "")
            + f"Demande : {demande}\n\nChoisis un agent et explique ton choix en une phrase."
        ),
        effort="low",
        schema=SCHEMA_ROUTAGE,
    )
    try:
        choix = json.loads(reponse)
    except ValueError as e:
        raise ErreurDefinitive(f"Réponse illisible du superviseur : {reponse[:200]}") from e
    if choix.get("agent") not in AGENTS:
        raise ErreurDefinitive(f"Agent inconnu choisi par le superviseur : {choix.get('agent')}")
    return choix["agent"], choix["raison"], fournisseur


# --- Agents -------------------------------------------------------------------------------------


def _consigne_agent(demande: str, contexte: str, historique: str) -> str:
    parties = []
    if contexte:
        parties.append(f"Profil de la marque :\n{contexte}")
    if historique:
        parties.append(f"Échanges précédents de la conversation :\n{historique}")
    parties.append(f"Demande : {demande}")
    parties.append("Réponds en français, en Markdown, avec un livrable directement utilisable.")
    return "\n\n".join(parties)


async def executer_agent(
    cle: str, demande: str, contexte: str, historique: str, titulaire: str = "claude", donnees: str = ""
) -> tuple[str, str]:
    """Renvoie (livrable, fournisseur qui a joué le poste).

    « donnees » : mesures réelles collectées avant l'appel (PageSpeed, Search Console…), à exploiter en priorité.
    """
    agent = AGENTS[cle]
    images = IMAGES.get()

    async def simulation() -> str:
        await asyncio.sleep(settings().duree_etape_simulee)
        livrable = _simuler_agent(cle, demande, contexte)
        if images:
            livrable = f"*{len(images)} image(s) jointe(s) reçue(s) par l'expert.*\n\n{livrable}"
        return f"## Données mesurées\n\n{donnees}\n\n{livrable}" if donnees else livrable

    contenu = _consigne_agent(demande, contexte, historique)
    if donnees:
        contenu = (
            "Données mesurées par les outils Google (réelles et à jour) : appuie ton livrable dessus en priorité "
            f"et cite les chiffres.\n\n{donnees}\n\n{contenu}"
        )
    if images:
        contenu = f"Le client a joint {len(images)} image(s) à sa demande : appuie ton livrable sur ce qu'elles montrent.\n\n{contenu}"
    return await jouer(
        titulaire, simulation=simulation, system=agent.consigne, contenu=contenu, outils=agent.outils, images=images
    )


SCHEMA_PLAN_ADS = {
    "type": "object",
    "properties": {
        "nom": {"type": "string"},
        "budget_quotidien_eur": {"type": "number"},
        "url_finale": {"type": "string"},
        "mots_cles": {"type": "array", "items": {"type": "string"}},
        "titres": {"type": "array", "items": {"type": "string"}},
        "descriptions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["nom", "budget_quotidien_eur", "url_finale", "mots_cles", "titres", "descriptions"],
    "additionalProperties": False,
}


async def extraire_plan_ads(demande: str, livrable: str, site: str) -> dict:
    """Transforme le livrable de l'agent Publicité en campagne Google Ads Search prête à créer."""
    if simule():
        return _simuler_plan_ads(demande, site)
    texte = await appeler_claude(
        system="Tu convertis des plans de campagne marketing en paramètres Google Ads, sans rien inventer d'autre.",
        contenu=(
            "À partir du plan ci-dessous, prépare une campagne Google Ads Search :\n"
            "- nom : court et explicite ;\n"
            "- budget_quotidien_eur : budget par jour (un budget total ou mensuel se divise par 30) ;\n"
            f"- url_finale : la page d'atterrissage du plan, sinon le site de la marque ({site or 'inconnu'}) ;\n"
            "- mots_cles : 5 à 20 mots-clés de recherche, sans les mots-clés négatifs ;\n"
            "- titres : 3 à 15 titres de 30 caractères maximum, espaces compris ;\n"
            "- descriptions : 2 à 4 descriptions de 90 caractères maximum.\n\n"
            f"Demande initiale : {demande}\n\nPlan :\n{livrable}"
        ),
        effort="low",
        schema=SCHEMA_PLAN_ADS,
    )
    try:
        return json.loads(texte)
    except ValueError as e:
        raise ErreurDefinitive(f"Plan Google Ads illisible : {texte[:200]}") from e


def _simuler_plan_ads(demande: str, site: str) -> dict:
    return {
        "nom": demande[:60].rstrip(" .") or "Campagne de lancement",
        "budget_quotidien_eur": 30,
        "url_finale": site if site.startswith("http") else (f"https://{site}" if site else ""),
        "mots_cles": ["logiciel facturation pme", "facture électronique", "logiciel devis facture", "facturation en ligne"],
        "titres": ["Facturation simple pour PME", "Essai gratuit 30 jours", "Gagnez 2 h par semaine", "Prêt en 5 minutes"],
        "descriptions": [
            "Créez devis et factures en quelques clics. Sans engagement, support en français.",
            "L'outil pensé pour les PME : facture électronique conforme et relances automatiques.",
        ],
    }


async def relire(
    cle: str, demande: str, contexte: str, brouillon: str, titulaire: str = "claude"
) -> tuple[str, str]:
    """Renvoie (livrable relu, fournisseur qui a joué)."""

    async def simulation() -> str:
        await asyncio.sleep(settings().duree_etape_simulee / 2)
        return brouillon + "\n\n---\n*Relu et validé par l'agent Relecture : ton, clarté et cohérence avec la marque.*"

    texte, fournisseur = await jouer(
        titulaire,
        simulation=simulation,
        system=(
            "Tu es l'agent Relecture d'une agence marketing. Tu vérifies et améliores le livrable d'un autre "
            "agent : exactitude, clarté, ton de la marque, orthographe, appel à l'action. Conserve la structure "
            "Markdown, les tableaux et les liens des sources. N'ajoute aucun fait, aucune source et aucune promesse "
            "de suivi ou de mise à jour. Renvoie uniquement la version finale du livrable."
        ),
        contenu=(
            (f"Profil de la marque :\n{contexte}\n\n" if contexte else "")
            + f"Demande initiale : {demande}\n\nLivrable de l'{AGENTS[cle].nom} :\n\n{brouillon}"
        ),
    )
    # L'avertissement et les sources ne dépendent pas du modèle : la relecture peut les retirer.
    debut_sources = brouillon.rfind(TITRE_SOURCES)
    if debut_sources != -1 and TITRE_SOURCES.strip() not in texte:
        texte += brouillon[debut_sources:]
    reglages = settings()
    sans_recherche = reglages.generateur == "gemini" and not reglages.recherche_web
    avis = AVIS_SANS_RECHERCHE if sans_recherche and "web_search" in AGENTS[cle].outils else ""
    return avis + texte, fournisseur


# --- Simulation ---------------------------------------------------------------------------------


def _simuler_agent(cle: str, demande: str, contexte: str) -> str:
    marque = re.search(r"^Marque : (.+)$", contexte, re.M)
    nom = marque.group(1) if marque else "votre marque"
    gabarits = {
        "contenu": (
            f"# {demande.rstrip('.').capitalize()}\n\n"
            f"**Accroche** : et si {nom} vous faisait gagner deux heures par semaine ?\n\n"
            "## Le constat\nVos équipes passent trop de temps sur des tâches répétitives.\n\n"
            "## Notre réponse\n- Un outil simple, prêt en 5 minutes\n- Des résultats mesurables dès le premier mois\n"
            "- Un accompagnement humain\n\n"
            "## Passez à l'action\n👉 Réservez votre démo gratuite dès aujourd'hui."
        ),
        "seo": (
            "# Audit SEO\n\n**Score global : 68/100**\n\n"
            "## Problèmes prioritaires\n1. **Title trop long** (72 caractères) : viser 55-60.\n"
            "2. **Meta description absente** sur 4 pages clés.\n3. **Deux balises H1** sur la page d'accueil.\n\n"
            "## Opportunités de mots-clés\n\n| Mot-clé | Intention | Difficulté |\n|---|---|---|\n"
            "| logiciel facturation pme | transactionnelle | moyenne |\n| facture électronique 2026 | informationnelle | faible |\n"
            "| devis en ligne gratuit | transactionnelle | élevée |\n\n"
            "## Correctifs recommandés\n- Réécrire les titles des 10 pages les plus visitées\n- Ajouter un maillage vers les pages produit"
        ),
        "ads": (
            "# Plan de campagne\n\n**Objectif** : générer des leads qualifiés · **KPI** : CPL < 40 €\n\n"
            "## Annonces Google Search\n\n| Titre (30 car.) | Description (90 car.) |\n|---|---|\n"
            f"| {nom[:22]} : essai gratuit | Simplifiez votre quotidien. Sans engagement, prêt en 5 minutes. |\n"
            "| Gagnez 2 h par semaine | L'outil pensé pour les PME. Démo gratuite et support en français. |\n\n"
            "## Budget\n- Google Search : 60 %\n- LinkedIn Ads : 30 %\n- Remarketing Meta : 10 %\n\n"
            "## Tests A/B\nAccroche « gain de temps » contre accroche « prix »."
        ),
        "veille": (
            "# Veille marché\n\n## Faits marquants\n- Un concurrent lance une offre freemium.\n"
            "- Le marché progresse de 12 % sur un an.\n\n"
            "## Comparatif concurrents\n\n| Concurrent | Prix d'entrée | Dernière annonce |\n|---|---|---|\n"
            "| Concurrent A | 19 €/mois | Intégration IA |\n| Concurrent B | 29 €/mois | Levée de fonds |\n\n"
            "## Opportunités\n- Se positionner sur l'accompagnement humain.\n\n"
            "*Mode simulé : aucune recherche web réelle n'a été faite.*"
        ),
        "social": (
            "# Calendrier éditorial\n\n| Date | Plateforme | Format | Sujet |\n|---|---|---|---|\n"
            "| Lundi | LinkedIn | Carrousel | 5 erreurs à éviter |\n| Mercredi | Instagram | Reel | Coulisses de l'équipe |\n"
            "| Vendredi | X | Thread | Chiffres clés du mois |\n\n"
            f"## Post LinkedIn\nChez {nom}, on a une conviction : la simplicité gagne toujours. 🚀\n\n"
            "#marketing #PME #productivité"
        ),
        "reporting": (
            "# Rapport de performance\n\n| KPI | Valeur | Évolution |\n|---|---|---|\n"
            "| Sessions | 12 400 | -8 % |\n| Leads | 310 | +12 % |\n| Coût par lead | 21 € | -5 % |\n\n"
            "## Ce qui marche\nLe trafic payant convertit mieux.\n\n"
            "## Recommandations\n1. Renforcer le budget LinkedIn.\n2. Relancer le blog pour regagner le trafic organique."
        ),
    }
    return gabarits[cle]


# --- Boîte de réception ------------------------------------------------------------------------


async def proposer_reponse(message: str, plateforme: str, contexte: str, titulaire: str = "claude") -> str:
    """Réponse proposée par l'agent Réseaux sociaux à un commentaire ou un message ; le client la relit avant envoi."""

    async def simulation() -> str:
        await asyncio.sleep(settings().duree_etape_simulee / 3)
        marque = re.search(r"^Marque : (.+)$", contexte, re.M)
        nom = marque.group(1) if marque else "toute l'équipe"
        if "?" in message:
            return f"Bonjour et merci pour votre message ! Nous vous répondons avec plaisir en privé dès aujourd'hui. À très vite, {nom}"
        return f"Merci beaucoup pour votre gentil message, ça nous fait très plaisir ! {nom}"

    texte, _ = await jouer(
        titulaire,
        simulation=simulation,
        system=(
            "Tu es l'agent Réseaux sociaux d'une agence marketing. Tu rédiges la réponse publique ou privée d'une "
            "entreprise à un client sur les réseaux sociaux : courte (1 à 3 phrases), chaleureuse, dans le ton de "
            "la marque, sans promesse que l'entreprise ne pourrait pas tenir. Si une information manque (horaires, "
            "prix), propose de la donner en message privé. Renvoie uniquement le texte de la réponse."
        ),
        contenu=(f"Profil de la marque :\n{contexte}\n\n" if contexte else "")
        + f"Plateforme : {plateforme}\nMessage du client :\n{message}",
        effort="low",
    )
    return texte.strip()
