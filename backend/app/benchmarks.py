"""Benchmarks des modèles, d'après l'API gratuite d'Artificial Analysis (artificialanalysis.ai).

Une fois par jour, on récupère la liste publique des modèles (une ou deux requêtes sur les 100 permises),
on retrouve le modèle configuré pour chaque fournisseur, et on note ses six attributs de carte sur 99
selon son rang parmi tous les modèles mesurés. Artificial Analysis doit être cité partout où ces données
sont affichées.
"""
import logging
import re
import statistics
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker

from .config import settings
from .db import Benchmark
from .generation import FOURNISSEURS, modele_de

log = logging.getLogger(__name__)

ADRESSE = "https://artificialanalysis.ai/api/v2/language/models/free"
CREATEURS = {"claude": "anthropic", "deepseek": "deepseek", "gemini": "google", "openai": "openai"}
FRAICHEUR = timedelta(hours=20)

CAPACITES = (
    "artificial_analysis_finance_and_accounting_index",
    "artificial_analysis_strategy_and_ops_index",
    "artificial_analysis_legal_index",
    "artificial_analysis_healthcare_and_medical_index",
    "artificial_analysis_engineering_index",
    "artificial_analysis_economics_index",
)


def _evals(m: dict) -> dict:
    return m.get("evaluations") or {}


def _capacites(m: dict) -> float | None:
    valeurs = [v for v in (_evals(m).get(c) for c in CAPACITES) if v is not None]
    return statistics.mean(valeurs) if valeurs else None


def _reactivite(m: dict) -> float | None:
    perf = m.get("performance") or {}
    return perf.get("median_time_to_first_answer_token_seconds") or perf.get("median_time_to_first_token_seconds")


def _prix(m: dict) -> float | None:
    prix = m.get("pricing") or {}
    entree, sortie = prix.get("price_1m_input_tokens"), prix.get("price_1m_output_tokens")
    # Prix moyen d'un million de tokens, avec trois fois plus d'entrée que de sortie.
    return None if entree is None or sortie is None else (3 * entree + sortie) / 4


# (clé, libellé, mesure, plus haut = meilleur, mise en forme de la valeur brute)
ATTRIBUTS: list[tuple[str, str, Callable[[dict], float | None], bool, Callable[[float], str]]] = [
    ("INT", "Intelligence", lambda m: _evals(m).get("artificial_analysis_intelligence_index"), True,
     lambda v: f"indice d'intelligence {v:.1f}"),
    ("PRO", "Métiers", _capacites, True, lambda v: f"indices métiers {v:.1f} en moyenne"),
    ("ING", "Ingénierie", lambda m: _evals(m).get("artificial_analysis_engineering_index"), True,
     lambda v: f"indice ingénierie {v:.1f}"),
    ("VIT", "Vitesse", lambda m: (m.get("performance") or {}).get("median_output_tokens_per_second"), True,
     lambda v: f"{v:.0f} tokens/s"),
    ("RÉA", "Réactivité", _reactivite, False, lambda v: f"première réponse en {v:.1f} s"),
    ("ÉCO", "Économie", _prix, False, lambda v: f"{v:.2f} $ le million de tokens"),
]


def _jetons(texte: str) -> set[str]:
    return {j for j in re.split(r"[^a-z0-9]+", texte.lower()) if j and j not in {"latest", "chat", "preview"}}


def trouver(fournisseur: str, modeles: list[dict]) -> dict | None:
    """Le modèle Artificial Analysis qui correspond au modèle configuré pour ce fournisseur."""
    impose = getattr(settings(), f"aa_slug_{fournisseur}")
    if impose:
        return next((m for m in modeles if m.get("slug") == impose), None)
    createur = CREATEURS[fournisseur]
    candidats = [m for m in modeles if createur in ((m.get("model_creator") or {}).get("name") or "").lower()]
    voulu = _jetons(modele_de(fournisseur))
    # Le plus de mots en commun avec l'identifiant configuré, puis le plus récent.
    return max(
        candidats,
        key=lambda m: (len(voulu & _jetons(m.get("slug") or "")), m.get("release_date") or ""),
        default=None,
    )


def noter(modele: dict, modeles: list[dict]) -> dict:
    """Les six attributs sur 99 : 40 pour le moins bon des modèles mesurés, 99 pour le meilleur."""
    attributs = []
    for cle, libelle, mesure, croissant, forme in ATTRIBUTS:
        valeurs = [v for v in map(mesure, modeles) if v is not None]
        brute = mesure(modele)
        if brute is None or len(valeurs) < 2:
            attributs.append({"cle": cle, "libelle": libelle, "valeur": 40, "detail": "non mesuré"})
            continue
        moins_bons = sum(v < brute if croissant else v > brute for v in valeurs)
        valeur = round(40 + 59 * moins_bons / (len(valeurs) - 1))
        attributs.append({"cle": cle, "libelle": libelle, "valeur": valeur, "detail": forme(brute)})
    return {
        "nom": modele.get("name", ""),
        "slug": modele.get("slug", ""),
        # Prix publics par million de tokens, pour estimer le coût des appels (tableau de bord).
        "prix_entree": (modele.get("pricing") or {}).get("price_1m_input_tokens"),
        "prix_sortie": (modele.get("pricing") or {}).get("price_1m_output_tokens"),
        "note": round(statistics.mean(a["valeur"] for a in attributs)),
        "attributs": attributs,
    }


async def _modeles() -> list[dict]:
    modeles, page = [], 1
    async with httpx.AsyncClient(timeout=30) as http:
        while True:
            reponse = await http.get(
                ADRESSE, params={"page": page}, headers={"x-api-key": settings().artificial_analysis_key}
            )
            reponse.raise_for_status()
            corps = reponse.json()
            modeles += corps.get("data") or []
            if not (corps.get("pagination") or {}).get("has_more") or page >= 5:
                return modeles
            page += 1


async def actualiser(sessions: async_sessionmaker, forcer: bool = False) -> None:
    """Met à jour les benchmarks des quatre fournisseurs (au plus une fois toutes les 20 heures)."""
    if not settings().artificial_analysis_key:
        return
    async with sessions() as session:
        recent = await session.get(Benchmark, "claude")
        if recent and not forcer and datetime.now(timezone.utc) - recent.maj_le < FRAICHEUR:
            return
        try:
            modeles = await _modeles()
        except (httpx.HTTPError, ValueError) as e:
            log.warning("Benchmarks Artificial Analysis indisponibles : %s", e)
            return
        for fournisseur in FOURNISSEURS:
            modele = trouver(fournisseur, modeles)
            donnees = noter(modele, modeles) if modele else None
            await session.merge(Benchmark(fournisseur=fournisseur, donnees=donnees, maj_le=datetime.now(timezone.utc)))
        await session.commit()
        log.info("Benchmarks mis à jour (%d modèles mesurés)", len(modeles))
