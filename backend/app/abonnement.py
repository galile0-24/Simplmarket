"""Budget mensuel du client : une seule enveloppe, qu'il répartit entre l'IA et la publicité.

Phase de test : rien n'est facturé. Le budget sert à mesurer ce que coûte le travail des experts et à
plafonner les dépenses ; la publicité est payée directement par le compte publicitaire du client.
- IA : coût réel des appels aux modèles ce mois-ci (en euros). À partir de 80 % du budget IA, un modèle plus
  léger prend le relais ; à 100 %, les nouvelles missions attendent le 1er du mois ou un budget plus élevé.
- Publicité : la part réservée par les propositions approuvées (voir propositions.py), jamais au-delà.
"""
from datetime import datetime, timezone
from typing import Literal

from sqlalchemy import func, select

from .config import settings
from .db import Consommation, Marque, cle_espace
from .portefeuille import rapport

Mode = Literal["normal", "allege", "pause"]
SEUIL_ALLEGE = 0.8
SEUIL_PAUSE = 1.0


def mode_pour(part: float) -> Mode:
    if part >= SEUIL_PAUSE:
        return "pause"
    return "allege" if part >= SEUIL_ALLEGE else "normal"


def debut_du_mois(maintenant: datetime) -> datetime:
    return maintenant.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def renouvellement(maintenant: datetime) -> datetime:
    debut = debut_du_mois(maintenant)
    return debut.replace(year=debut.year + 1, month=1) if debut.month == 12 else debut.replace(month=debut.month + 1)


def budget_ia_par_defaut() -> float:
    """Tant que le client n'a pas fixé son budget IA : une petite enveloppe de sécurité."""
    return round(settings().abonnement_base_usd * settings().taux_usd_eur, 2)


async def depense_ia_du_mois(session, maintenant: datetime | None = None) -> float:
    """Coût réel des modèles ce mois-ci, en euros (les tests de charge ne comptent pas)."""
    debut = debut_du_mois(maintenant or datetime.now(timezone.utc))
    usd = await session.scalar(
        select(func.coalesce(func.sum(Consommation.cout_usd), 0))
        .where(Consommation.cree_le >= debut, Consommation.source != "test de charge")
    ) or 0
    return round(float(usd) * settings().taux_usd_eur, 2)


async def utilisation(session) -> dict:
    """Budget du mois et part consommée côté IA, pour l'interface et pour le worker."""
    marque = await session.get(Marque, cle_espace(session))
    fixe = float(marque.budget_ia_mensuel_eur or 0) if marque else 0.0
    budget = fixe if fixe > 0 else budget_ia_par_defaut()
    depense = await depense_ia_du_mois(session)
    part = depense / budget if budget > 0 else 0.0
    mode = mode_pour(part)
    # Portefeuille rempli à la main et vide : plus de nouvelles missions avant un nouveau versement.
    r = await rapport(session)
    portefeuille_vide = r["actif"] and r["solde"] <= 0
    return {"budget_ia": budget, "budget_ia_fixe": fixe > 0, "depense_ia": depense, "part": part,
            "mode": "pause" if portefeuille_vide else mode, "portefeuille_vide": portefeuille_vide,
            "renouvellement": renouvellement(datetime.now(timezone.utc))}


def message_pause(renouvelle_le: datetime, portefeuille_vide: bool = False) -> str:
    if portefeuille_vide:
        return "Le portefeuille est vide : ajoutez de l'argent dans l'onglet Budget pour relancer les experts."
    return (f"Le budget IA de ce mois est atteint. Il repart le {renouvelle_le:%d/%m/%Y} ; pour continuer d'ici "
            "là, augmentez la part IA de votre budget dans l'onglet Budget.")
