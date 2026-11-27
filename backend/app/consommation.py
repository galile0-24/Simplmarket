"""Consommation des modèles d'IA : tokens, recherches web et coût estimé de chaque appel.

Les appels sont notés là où ils partent (generation.appeler_claude / appeler_compatible) dans un collecteur
propre à la tâche en cours (variable de contexte), puis enregistrés en base par celui qui a lancé le travail :
le worker pour une mission, l'API pour une détection de site, un aperçu ou une campagne Google Ads.
"""
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from .credits import decompter, facture_eur, facturation_active
from .db import Benchmark, Consommation

# Prix publics en dollars par million de tokens (entrée, sortie), lecture du cache comprise à part.
PRIX_CLAUDE = {
    "claude-opus-5-5": (4.0, 20.0, 0.20),
    "claude-sonnet-5-5": (2.0, 10.0, 0.20),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
    "claude-fable-5-1": (10.0, 50.0, 1.0),
}
# Autres fournisseurs, quand Artificial Analysis n'a pas (encore) donné leur prix : tarifs publics relevés à la
# main, en dollars par million de tokens (entrée sans cache, sortie). Estimations, à revoir si les tarifs changent.
PRIX_COMPATIBLES = {"deepseek": (0.28, 0.42), "gemini": (0.30, 2.50)}
# Recherche web Claude : 10 $ les 1 000 recherches. La lecture de page (web_fetch) n'est facturée qu'en tokens.
PRIX_RECHERCHE = 10.0 / 1000


@dataclass
class Appel:
    fournisseur: str
    modele: str
    tokens_entree: int
    tokens_sortie: int
    tokens_cache: int = 0
    recherches_web: int = 0


_COURANT: ContextVar[list[Appel] | None] = ContextVar("consommation", default=None)


def noter(appel: Appel) -> None:
    """Appelé à chaque réponse d'un modèle ; sans collecteur actif, l'appel n'est pas compté."""
    collecteur = _COURANT.get()
    if collecteur is not None:
        collecteur.append(appel)


@contextmanager
def collecte() -> Iterator[list[Appel]]:
    """Collecte les appels faits dans ce bloc (y compris dans les tâches asynchrones qu'il lance)."""
    collecteur: list[Appel] = []
    jeton = _COURANT.set(collecteur)
    try:
        yield collecteur
    finally:
        _COURANT.reset(jeton)


async def cout(session, appel: Appel) -> float | None:
    """Coût estimé en dollars ; None si le prix du modèle est inconnu."""
    if appel.fournisseur == "claude":
        prix = next((p for nom, p in PRIX_CLAUDE.items() if appel.modele.startswith(nom)), None)
        if prix is None:
            return None
        entree, sortie, cache = prix
        return (
            appel.tokens_entree * entree + appel.tokens_sortie * sortie + appel.tokens_cache * cache
        ) / 1e6 + appel.recherches_web * PRIX_RECHERCHE
    # Autres fournisseurs : prix relevés par Artificial Analysis, s'ils sont connus.
    benchmark = await session.get(Benchmark, appel.fournisseur)
    donnees = (benchmark.donnees or {}) if benchmark else {}
    entree, sortie = donnees.get("prix_entree"), donnees.get("prix_sortie")
    if entree is None or sortie is None:
        if appel.fournisseur not in PRIX_COMPATIBLES:
            return None
        entree, sortie = PRIX_COMPATIBLES[appel.fournisseur]
    return (appel.tokens_entree * entree + appel.tokens_sortie * sortie) / 1e6


async def enregistrer(session, appels: list[Appel], source: str, job_id: uuid.UUID | None = None) -> None:
    """Ajoute les appels collectés à la session et les décompte du crédit (le commit reste à l'appelant)."""
    for appel in appels:
        cout_usd = await cout(session, appel)
        facture = facture_eur(cout_usd) if facturation_active() else None
        paye_par = await decompter(session, appel.fournisseur, facture)
        session.add(Consommation(
            source=source,
            job_id=job_id,
            fournisseur=appel.fournisseur,
            modele=appel.modele,
            tokens_entree=appel.tokens_entree,
            tokens_sortie=appel.tokens_sortie,
            tokens_cache=appel.tokens_cache,
            recherches_web=appel.recherches_web,
            cout_usd=cout_usd,
            facture_eur=facture,
            paye_par=paye_par,
        ))
