"""Crédits prépayés par modèle : recharges par Stripe Checkout, décompte de la consommation avec la marge
de l'agence, et liste des modèles qui ont encore du crédit (pour le remplacement automatique).

Le crédit n'est ajouté qu'une fois le paiement confirmé par Stripe : par le webhook signé, ou par la
vérification de la session au retour du client. Les deux chemins sont idempotents (une recharge n'est
créditée qu'une fois, sous verrou de ligne).
"""
import hashlib
import hmac
import time
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone

import httpx
from sqlalchemy import select

from .config import settings
from .db import CompteFacturation, Credit, Recharge, cle_espace, espace_de

STRIPE = "https://api.stripe.com/v1"
MONTANT_MIN, MONTANT_MAX = 5, 500
# Tolérance sur l'horodatage d'un webhook Stripe (rejeu).
TOLERANCE_WEBHOOK = 300
SEUIL_ALERTE = 0.20

# Modèles qui ont encore du crédit pour la tâche en cours (None : pas de limite). Posé par le worker.
AUTORISES: ContextVar[set[str] | None] = ContextVar("fournisseurs_autorises", default=None)


def autorise(fournisseur: str) -> bool:
    autorises = AUTORISES.get()
    return autorises is None or fournisseur in autorises


class ErreurPaiement(Exception):
    """Paiement impossible ou refusé ; le message est lisible par le client."""


def facturation_active() -> bool:
    return bool(settings().stripe_secret_key)


def mode_test() -> bool:
    return settings().stripe_secret_key.startswith(("sk_test_", "rk_test_"))


def packs() -> list[int]:
    return [int(p) for p in settings().packs_credits.split(",") if p.strip().isdigit()]


def facture_eur(cout_usd: float | None) -> float | None:
    """Ce qui est décompté du crédit du client pour un appel : prix public en euros + marge."""
    if cout_usd is None:
        return None
    r = settings()
    return cout_usd * r.taux_usd_eur * (1 + r.marge_credits)


async def stripe(methode: str, chemin: str, data: dict | None = None, params: dict | None = None,
                  idempotence: str | None = None) -> dict:
    entetes = {"Authorization": f"Bearer {settings().stripe_secret_key}"}
    if idempotence:
        # Rejouer la même opération (worker relancé) ne crée pas de doublon chez Stripe.
        entetes["Idempotency-Key"] = idempotence
    try:
        async with httpx.AsyncClient(timeout=30) as http:
            reponse = await http.request(methode, f"{STRIPE}/{chemin}", data=data, params=params, headers=entetes)
    except httpx.HTTPError as e:
        raise ErreurPaiement("Le service de paiement est injoignable. Réessayez dans un instant.") from e
    corps = reponse.json()
    if reponse.status_code >= 400:
        message = (corps.get("error") or {}).get("message", "")
        raise ErreurPaiement(f"Le paiement n'a pas pu être préparé ({message or reponse.status_code}).")
    return corps


async def creer_paiement(session, fournisseur: str, nom_modele: str, montant: float) -> str:
    """Crée la recharge (en attente) et la page de paiement Stripe ; renvoie l'adresse de cette page."""
    if not facturation_active():
        raise ErreurPaiement("Les recharges ne sont pas encore activées (clé Stripe absente).")
    if not MONTANT_MIN <= montant <= MONTANT_MAX:
        raise ErreurPaiement(f"Choisissez un montant entre {MONTANT_MIN} et {MONTANT_MAX} €.")
    recharge = Recharge(fournisseur=fournisseur, montant_eur=round(montant, 2))
    session.add(recharge)
    await session.flush()
    interface = settings().url_interface
    paiement = await stripe("POST", "checkout/sessions", {
        "mode": "payment",
        # Stripe émet une facture (PDF) pour chaque recharge.
        "invoice_creation[enabled]": "true",
        "client_reference_id": str(recharge.id),
        "metadata[recharge_id]": str(recharge.id),
        "line_items[0][quantity]": "1",
        "line_items[0][price_data][currency]": "eur",
        "line_items[0][price_data][unit_amount]": str(round(montant * 100)),
        "line_items[0][price_data][product_data][name]": f"Crédit {nom_modele} · {montant:g} €",
        "success_url": f"{interface}/?recharge=ok&session_id={{CHECKOUT_SESSION_ID}}",
        "cancel_url": f"{interface}/?recharge=annulee",
    })
    recharge.stripe_session = paiement["id"]
    await session.commit()
    return paiement["url"]


async def crediter(session, recharge_id: uuid.UUID, stripe_session: str) -> Recharge | None:
    """Ajoute le crédit d'une recharge payée, une seule fois (verrou sur la recharge)."""
    recharge = await session.scalar(select(Recharge).where(Recharge.id == recharge_id).with_for_update())
    if recharge is None or recharge.stripe_session != stripe_session:
        return None
    if recharge.statut != "payee":
        # Appel depuis le webhook (session système) : le crédit va à l'espace de la recharge.
        session.info["espace"] = recharge.espace_id
        cle = cle_espace(session, fournisseur=recharge.fournisseur)
        credit = await session.get(Credit, cle, with_for_update=True) or Credit(
            **cle, solde_eur=0, reference_eur=0, total_recharge_eur=0)
        credit.solde_eur = max(credit.solde_eur, 0) + recharge.montant_eur
        credit.reference_eur = credit.solde_eur
        credit.total_recharge_eur += recharge.montant_eur
        await session.merge(credit)
        recharge.statut, recharge.payee_le = "payee", datetime.now(timezone.utc)
    await session.commit()
    return recharge


async def verifier_session(session, stripe_session: str) -> Recharge | None:
    """Au retour du client : demande à Stripe si la session est payée, et crédite si c'est le cas."""
    paiement = await stripe("GET", f"checkout/sessions/{stripe_session}")
    if paiement.get("payment_status") != "paid":
        return None
    return await crediter(session, uuid.UUID(paiement["metadata"]["recharge_id"]), paiement["id"])


def verifier_signature(corps: bytes, entete: str, secret: str, maintenant: float | None = None) -> bool:
    """Signature Stripe : HMAC-SHA256 de « horodatage.corps », comparée aux valeurs v1 de l'en-tête."""
    parties = [p.split("=", 1) for p in entete.split(",") if "=" in p]
    horodatage = next((v for k, v in parties if k == "t"), None)
    signatures = [v for k, v in parties if k == "v1"]
    if not horodatage or not signatures or not horodatage.isdigit():
        return False
    if abs((maintenant or time.time()) - int(horodatage)) > TOLERANCE_WEBHOOK:
        return False
    attendu = hmac.new(secret.encode(), f"{horodatage}.".encode() + corps, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(attendu, s) for s in signatures)


async def decompter(session, fournisseur: str, montant: float | None) -> str | None:
    """Paie un appel : par le crédit prépayé du modèle s'il en reste (le solde peut passer légèrement sous zéro),
    sinon sur la facture du mois. Renvoie « credit », « facture », ou None hors facturation."""
    if not montant or not facturation_active() or espace_de(session) is None:
        return None
    credit = await session.get(Credit, cle_espace(session, fournisseur=fournisseur), with_for_update=True)
    if credit is None or credit.solde_eur <= 0:
        return "facture"
    credit.solde_eur -= montant
    return "credit"


async def fournisseurs_autorises(session) -> set[str] | None:
    """Modèles qui peuvent travailler : ceux qui ont encore du crédit, ou tous (None) quand la facturation est
    désactivée ou qu'un moyen de paiement est enregistré (le reste part sur la facture du mois)."""
    if not facturation_active():
        return None
    compte = await session.get(CompteFacturation, cle_espace(session))
    if compte and compte.moyen_defaut:
        return None
    return {c.fournisseur for c in await session.scalars(select(Credit).where(Credit.solde_eur > 0))}
