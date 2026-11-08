"""Appels au modèle : par l'API Claude ou Gemini, ou simulés (gratuits) pour les tests et la démo cloud."""
import asyncio
import json
import logging
import re

import anthropic
import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types

from .agents import AGENTS
from .config import settings

log = logging.getLogger(__name__)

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

# Équivalents Gemini des outils serveur : recherche Google et lecture d'URL.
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


def simule() -> bool:
    return settings().generateur == "simule"


async def appeler_modele(
    system: str,
    contenu: str,
    outils: tuple[str, ...] = (),
    effort: str | None = None,
    schema: dict | None = None,
) -> str:
    """Appelle le fournisseur choisi par GENERATEUR."""
    appel = appeler_gemini if settings().generateur == "gemini" else appeler_claude
    return await appel(system, contenu, outils, effort, schema)


async def appeler_claude(
    system: str,
    contenu: str,
    outils: tuple[str, ...] = (),
    effort: str | None = None,
    schema: dict | None = None,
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

    messages: list = [{"role": "user", "content": contenu}]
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
        log.warning("API Claude (%s) : %s", e.status_code, e.message)
        raise ErreurDefinitive(f"Le modèle n'a pas pu traiter cette demande (erreur {e.status_code}).") from e

    if reponse.stop_reason == "refusal":
        raise ErreurDefinitive("Le modèle a refusé cette demande.")
    # Avec des outils, le texte écrit avant les recherches (« Je vais chercher… ») n'est pas la réponse :
    # on garde le texte qui suit le dernier bloc d'outil.
    blocs = list(reponse.content)
    dernier_outil = max((i for i, b in enumerate(blocs) if b.type != "text"), default=-1)
    texte = "".join(b.text for b in blocs[dernier_outil + 1 :] if b.type == "text").strip()
    return texte or "".join(b.text for b in blocs if b.type == "text").strip()


async def appeler_gemini(
    system: str,
    contenu: str,
    outils: tuple[str, ...] = (),
    effort: str | None = None,
    schema: dict | None = None,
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

    client = genai.Client(
        api_key=reglages.gemini_api_key or None,
        http_options=genai_types.HttpOptions(timeout=DELAI_GEMINI_MS),
    )
    try:
        async with client.aio as session:
            reponse = await session.models.generate_content(
                model=reglages.modele_gemini, contents=contenu, config=config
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


async def choisir_agent(demande: str, historique: str) -> tuple[str, str]:
    """Renvoie (clé de l'agent, raison du choix)."""
    if simule():
        await asyncio.sleep(settings().duree_etape_simulee / 3)
        texte = demande.lower()
        scores = {cle: sum(mot in texte for mot in a.mots_cles) for cle, a in AGENTS.items()}
        cle = max(scores, key=scores.get) if max(scores.values()) else "contenu"
        return cle, f"Mots-clés de la demande proches du périmètre de l'{AGENTS[cle].nom}."

    catalogue = "\n".join(f"- {cle} : {a.description}" for cle, a in AGENTS.items())
    reponse = await appeler_modele(
        system="Tu es le superviseur d'une agence marketing. Tu confies chaque demande à l'agent le plus adapté.",
        contenu=(
            f"Agents disponibles :\n{catalogue}\n\n"
            + (f"Échanges précédents de la conversation :\n{historique}\n\n" if historique else "")
            + f"Demande : {demande}\n\nChoisis un agent et explique ton choix en une phrase."
        ),
        effort="low",
        schema=SCHEMA_ROUTAGE,
    )
    choix = json.loads(reponse)
    return choix["agent"], choix["raison"]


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


async def executer_agent(cle: str, demande: str, contexte: str, historique: str) -> str:
    agent = AGENTS[cle]
    if simule():
        await asyncio.sleep(settings().duree_etape_simulee)
        return _simuler_agent(cle, demande, contexte)
    return await appeler_modele(
        system=agent.consigne,
        contenu=_consigne_agent(demande, contexte, historique),
        outils=agent.outils,
    )


async def relire(cle: str, demande: str, contexte: str, brouillon: str) -> str:
    if simule():
        await asyncio.sleep(settings().duree_etape_simulee / 2)
        return brouillon + "\n\n---\n*Relu et validé par l'agent Relecture : ton, clarté et cohérence avec la marque.*"
    texte = await appeler_modele(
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
    return (AVIS_SANS_RECHERCHE if sans_recherche and "web_search" in AGENTS[cle].outils else "") + texte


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
