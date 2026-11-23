"""Facturation après usage : décompte crédit ou facture, facture mensuelle Stripe, webhooks, alertes de budget.

Lancement : python -m pytest tests
"""
import asyncio
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app import credits, facturation
from app.db import AlerteBudget, CompteFacturation, Credit, Facture


def reglages(**kw):
    base = dict(stripe_secret_key="sk_test_123", marge_credits=0.30, taux_usd_eur=0.92, tva=0.20,
                delai_paiement_jours=15, url_interface="http://localhost:8080", smtp_hote="")
    return SimpleNamespace(**{**base, **kw})


@pytest.fixture(autouse=True)
def stripe_test(monkeypatch):
    monkeypatch.setattr(credits, "settings", lambda: reglages())
    monkeypatch.setattr(facturation, "settings", lambda: reglages())


ESPACE = uuid.uuid4()


class Session:
    """Session en mémoire : objets rangés par (classe, clé)."""

    def __init__(self, *objets, resultat=None):
        self.objets = {}
        for o in objets:
            self.add(o)
        self.resultat, self.commits = resultat, 0
        self.info = {"espace": ESPACE}

    def add(self, o):
        cle = getattr(o, "fournisseur", None) or getattr(o, "id", None) or 1
        self.objets[(type(o), cle)] = o

    async def get(self, modele, cle, with_for_update=False):
        if isinstance(cle, dict):
            cle = next((v for k, v in cle.items() if k != "espace_id"), 1)
        return self.objets.get((modele, cle))

    async def scalar(self, requete):
        return self.resultat

    async def scalars(self, requete):
        return SimpleNamespace(all=lambda: [o for (t, _), o in self.objets.items() if t is AlerteBudget])

    async def flush(self):
        pass

    async def commit(self):
        self.commits += 1


def test_periodes():
    assert facturation.periode_precedente(datetime(2026, 1, 1, 2, tzinfo=timezone.utc)) == "2025-12"
    assert facturation.periode_precedente(datetime(2026, 11, 1, tzinfo=timezone.utc)) == "2026-10"
    debut, fin = facturation.bornes("2026-12")
    assert (debut.month, fin.year, fin.month) == (12, 2027, 1)


def test_credit_d_abord_puis_facture():
    session = Session(Credit(fournisseur="claude", solde_eur=0.5, reference_eur=10, total_recharge_eur=10))
    assert asyncio.run(credits.decompter(session, "claude", 0.8)) == "credit"
    assert session.objets[(Credit, "claude")].solde_eur == pytest.approx(-0.3)
    # Crédit épuisé (ou jamais rechargé) : l'appel part sur la facture du mois.
    assert asyncio.run(credits.decompter(session, "claude", 0.2)) == "facture"
    assert asyncio.run(credits.decompter(session, "gemini", 0.2)) == "facture"


def test_moyen_enregistre_autorise_tous_les_modeles():
    avec_moyen = Session(CompteFacturation(moyen_defaut="pm_1"))
    assert asyncio.run(credits.fournisseurs_autorises(avec_moyen)) is None


def faux_stripe(monkeypatch, reponses: dict, echec: str | None = None):
    appels = []

    async def stripe(methode, chemin, data=None, params=None, idempotence=None):
        appels.append((methode, chemin, data or {}, idempotence))
        if echec and chemin.endswith(echec):
            raise credits.ErreurPaiement("Votre carte a été refusée.")
        for fin, reponse in reponses.items():
            if chemin.endswith(fin):
                return reponse
        return {"id": f"x_{len(appels)}"}

    monkeypatch.setattr(facturation, "stripe", stripe)
    return appels


def conso(monkeypatch, lignes):
    async def du_mois(session, periode):
        return {"lignes_facture": lignes, "total_eur": sum(l["montant_ht"] for l in lignes)}

    monkeypatch.setattr(facturation, "consommation_du_mois", du_mois)


LIGNES = [dict(fournisseur="claude", nom="Claude", montant_ht=12.4, appels=30),
          dict(fournisseur="gemini", nom="Gemini", montant_ht=1.6, appels=12)]


def test_facture_mensuelle_prelevee(monkeypatch):
    conso(monkeypatch, LIGNES)
    appels = faux_stripe(monkeypatch, {
        "tax_rates": {"id": "txr_1"}, "invoices": {"id": "in_1"},
        "finalize": {"id": "in_1", "number": "SM-0001", "total": 1680, "hosted_invoice_url": "https://h", "invoice_pdf": "https://p"},
        "pay": {"status": "paid"},
    })
    session = Session(CompteFacturation(stripe_client="cus_1", moyen_defaut="pm_1"))
    facture = asyncio.run(facturation.facturer_mois(session, "2026-10"))
    assert (facture.numero, facture.montant_ht, facture.tva, facture.montant_ttc, facture.statut) == (
        "SM-0001", 14.0, 2.8, 16.8, "payee")
    lignes = [a for a in appels if a[1] == "invoiceitems"]
    assert [l[2]["amount"] for l in lignes] == ["1240", "160"] and all(l[2]["tax_rates[0]"] == "txr_1" for l in lignes)
    facture_stripe = next(a for a in appels if a[1] == "invoices")
    assert facture_stripe[2]["collection_method"] == "charge_automatically"
    # Chaque appel porte une clé d'idempotence : un worker relancé ne crée pas de doublon.
    assert all(a[3] for a in appels if a[0] == "POST")


def test_facture_sans_moyen_envoyee_par_email_et_refus(monkeypatch):
    conso(monkeypatch, LIGNES)
    appels = faux_stripe(monkeypatch, {"finalize": {"id": "in_2", "total": 1680}})
    session = Session(CompteFacturation(stripe_client="cus_1"))
    facture = asyncio.run(facturation.facturer_mois(session, "2026-10"))
    envoi = next(a for a in appels if a[1] == "invoices")
    assert envoi[2]["collection_method"] == "send_invoice" and envoi[2]["days_until_due"] == "15"
    assert any(a[1].endswith("/send") for a in appels) and facture.statut == "a_payer"

    faux_stripe(monkeypatch, {"finalize": {"id": "in_3", "total": 1680}}, echec="/pay")
    session = Session(CompteFacturation(stripe_client="cus_1", moyen_defaut="pm_1"))
    facture = asyncio.run(facturation.facturer_mois(session, "2026-10"))
    assert facture.statut == "echec" and "refusée" in facture.erreur


def test_pas_de_facture_pour_quelques_centimes_ni_deux_fois(monkeypatch):
    conso(monkeypatch, [dict(fournisseur="claude", nom="Claude", montant_ht=0.2, appels=1)])
    appels = faux_stripe(monkeypatch, {})
    assert asyncio.run(facturation.facturer_mois(Session(), "2026-10")) is None
    existante = Facture(periode="2026-10", montant_ht=1, tva=0.2, montant_ttc=1.2)
    assert asyncio.run(facturation.facturer_mois(Session(resultat=existante), "2026-10")) is existante
    assert appels == []


def test_webhook_facture_payee_puis_refusee():
    facture = Facture(periode="2026-10", montant_ht=1, tva=0.2, montant_ttc=1.2, statut="a_payer", stripe_facture="in_9")
    session = Session(resultat=facture)
    asyncio.run(facturation.evenement_stripe(session, {"type": "invoice.payment_failed", "data": {"object": {"id": "in_9"}}}))
    assert facture.statut == "echec"
    asyncio.run(facturation.evenement_stripe(session, {"type": "invoice.paid", "data": {"object": {"id": "in_9"}}}))
    assert facture.statut == "payee" and facture.erreur is None


def test_premier_moyen_enregistre_devient_celui_par_defaut(monkeypatch):
    page = {"mode": "setup", "customer": "cus_1", "setup_intent": {"status": "succeeded", "payment_method": "pm_sepa"}}
    appels = faux_stripe(monkeypatch, {"cs_1": page})
    session = Session(CompteFacturation(stripe_client="cus_1"))
    assert asyncio.run(facturation.confirmer_moyen(session, "cs_1")) == "pm_sepa"
    assert session.objets[(CompteFacturation, 1)].moyen_defaut == "pm_sepa"
    assert ("POST", "customers/cus_1", {"invoice_settings[default_payment_method]": "pm_sepa"}, None) in appels
    # Une session d'un autre client Stripe est ignorée.
    faux_stripe(monkeypatch, {"cs_2": {**page, "customer": "cus_autre"}})
    assert asyncio.run(facturation.confirmer_moyen(session, "cs_2")) is None


def test_alerte_declenchee_une_fois_par_mois(monkeypatch):
    conso(monkeypatch, [dict(fournisseur="claude", nom="Claude", montant_ht=60, appels=1)])
    a50 = AlerteBudget(id=uuid.uuid4(), seuil_eur=50, par_email=False)
    a100 = AlerteBudget(id=uuid.uuid4(), seuil_eur=100, par_email=False)
    session = Session(a50, a100)
    novembre = datetime(2026, 11, 6, tzinfo=timezone.utc)
    assert asyncio.run(facturation.verifier_alertes(session, novembre)) == [a50]
    assert asyncio.run(facturation.verifier_alertes(session, novembre)) == []
    assert asyncio.run(facturation.verifier_alertes(session, datetime(2026, 12, 2, tzinfo=timezone.utc))) == [a50]
