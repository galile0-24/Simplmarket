"""Les étapes de génération d'un contenu : recherche -> rédaction -> relecture.

Dans le projet final, ces étapes deviendront les agents LangGraph (Researcher, Copywriter, Critic).
"""
import asyncio

import anthropic

from .config import settings

ETAPES = ("recherche", "redaction", "relecture")

FORMATS = {
    "linkedin": "un post LinkedIn",
    "tweet": "un tweet de moins de 280 caractères",
    "email": "un email de prospection B2B",
}

# Modèles qui acceptent le repli automatique côté serveur en cas de refus.
MODELES_AVEC_REPLI = {"claude-opus-5-5", "claude-opus-5", "claude-fable-5-1", "claude-sonnet-5-5"}


class ErreurDefinitive(Exception):
    """Erreur qu'il est inutile de retenter (requête refusée, clé invalide…)."""


class ErreurTemporaire(Exception):
    """Erreur passagère (limite de débit, service surchargé) : la tâche sera retentée."""


def _consigne(etape: str, sujet: str, format: str, precedentes: dict[str, str]) -> str:
    cible = FORMATS[format]
    if etape == "recherche":
        return (
            f"Je prépare {cible} sur le sujet suivant : {sujet}\n\n"
            "Donne 5 angles ou arguments clés, en une ligne chacun."
        )
    if etape == "redaction":
        return (
            f"Rédige {cible} sur le sujet : {sujet}\n\n"
            f"Appuie-toi sur ces notes :\n{precedentes['recherche']}\n\n"
            "Renvoie uniquement le texte, sans commentaire."
        )
    return (
        f"Voici un brouillon pour {cible} :\n\n{precedentes['redaction']}\n\n"
        "Corrige-le et rends-le plus percutant. Renvoie uniquement la version finale."
    )


def _simuler(etape: str, sujet: str, format: str, precedentes: dict[str, str]) -> str:
    if etape == "recherche":
        return "\n".join(f"- Angle {i} sur « {sujet} »" for i in range(1, 6))
    if etape == "redaction":
        return f"Brouillon ({FORMATS[format]}) : {sujet}. Nos 5 angles en bref…"
    return precedentes["redaction"].replace("Brouillon", "Version finale", 1)


async def executer_etape(etape: str, sujet: str, format: str, precedentes: dict[str, str]) -> str:
    reglages = settings()
    if reglages.generateur == "simule":
        await asyncio.sleep(reglages.duree_etape_simulee)
        return _simuler(etape, sujet, format, precedentes)

    client = anthropic.AsyncAnthropic(api_key=reglages.anthropic_api_key or None)
    options = {}
    if reglages.modele in MODELES_AVEC_REPLI:
        options = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    try:
        reponse = await client.beta.messages.create(
            model=reglages.modele,
            max_tokens=16000,
            output_config={"effort": reglages.effort},
            system="Tu es rédacteur dans une agence marketing B2B. Tu écris en français.",
            messages=[{"role": "user", "content": _consigne(etape, sujet, format, precedentes)}],
            **options,
        )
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
    return "".join(bloc.text for bloc in reponse.content if bloc.type == "text").strip()
