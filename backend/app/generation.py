"""Appels au modèle : par l'API Claude, ou simulés (gratuits) pour les tests et la démo cloud."""
import asyncio
import json
import re

import anthropic

from .agents import AGENTS
from .config import settings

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

# Un tour d'outils serveur trop long est mis en pause par l'API : on le relance au plus ce nombre de fois.
MAX_REPRISES_PAUSE = 5


class ErreurDefinitive(Exception):
    """Erreur qu'il est inutile de retenter (requête refusée, clé invalide…)."""


class ErreurTemporaire(Exception):
    """Erreur passagère (limite de débit, service surchargé) : la tâche sera retentée."""


def simule() -> bool:
    return settings().generateur == "simule"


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


async def choisir_agent(demande: str, historique: str) -> tuple[str, str]:
    """Renvoie (clé de l'agent, raison du choix)."""
    if simule():
        await asyncio.sleep(settings().duree_etape_simulee / 3)
        texte = demande.lower()
        scores = {cle: sum(mot in texte for mot in a.mots_cles) for cle, a in AGENTS.items()}
        cle = max(scores, key=scores.get) if max(scores.values()) else "contenu"
        return cle, f"Mots-clés de la demande proches du périmètre de l'{AGENTS[cle].nom}."

    catalogue = "\n".join(f"- {cle} : {a.description}" for cle, a in AGENTS.items())
    reponse = await appeler_claude(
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
    return await appeler_claude(
        system=agent.consigne,
        contenu=_consigne_agent(demande, contexte, historique),
        outils=agent.outils,
    )


async def relire(cle: str, demande: str, contexte: str, brouillon: str) -> str:
    if simule():
        await asyncio.sleep(settings().duree_etape_simulee / 2)
        return brouillon + "\n\n---\n*Relu et validé par l'agent Relecture : ton, clarté et cohérence avec la marque.*"
    return await appeler_claude(
        system=(
            "Tu es l'agent Relecture d'une agence marketing. Tu vérifies et améliores le livrable d'un autre "
            "agent : exactitude, clarté, ton de la marque, orthographe, appel à l'action. Conserve la structure "
            "Markdown, les tableaux et les liens des sources. Renvoie uniquement la version finale du livrable."
        ),
        contenu=(
            (f"Profil de la marque :\n{contexte}\n\n" if contexte else "")
            + f"Demande initiale : {demande}\n\nLivrable de l'{AGENTS[cle].nom} :\n\n{brouillon}"
        ),
    )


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
