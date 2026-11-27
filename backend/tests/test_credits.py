"""Crédits par modèle : signature Stripe, crédit idempotent, marge, bascule quand un modèle n'a plus de crédit.

Lancement : python -m pytest tests
"""
import asyncio
import hashlib
import hmac
import uuid
from types import SimpleNamespace

import httpx
import pytest

from app import credits, generation
from app.db import Credit, Recharge


def reglages(**kw):
    base = dict(stripe_secret_key="sk_test_123", stripe_webhook_secret="whsec_x", marge_credits=0.30,
                taux_usd_eur=0.92, packs_credits="10,25,50,100", url_interface="http://localhost:8080")
    return SimpleNamespace(**{**base, **kw})


def signer(corps: bytes, secret: str, t: int) -> str:
    return f"t={t},v1=" + hmac.new(secret.encode(), f"{t}.".encode() + corps, hashlib.sha256).hexdigest()


def test_signature_valide_invalide_et_perimee():
    corps = b'{"type":"checkout.session.completed"}'
    entete = signer(corps, "whsec_x", 1_000_000)
    assert credits.verifier_signature(corps, entete, "whsec_x", maintenant=1_000_100)
    assert not credits.verifier_signature(corps, entete, "autre", maintenant=1_000_100)
    assert not credits.verifier_signature(corps + b" ", entete, "whsec_x", maintenant=1_000_100)
    assert not credits.verifier_signature(corps, entete, "whsec_x", maintenant=1_000_000 + 301)
    assert not credits.verifier_signature(corps, "n'importe quoi", "whsec_x")


def test_facture_avec_marge(monkeypatch):
    monkeypatch.setattr(credits, "settings", lambda: reglages())
    assert credits.facture_eur(1.0) == pytest.approx(0.92 * 1.30)
    assert credits.facture_eur(None) is None
    assert credits.packs() == [10, 25, 50, 100]
    assert credits.mode_test()


ESPACE = uuid.uuid4()


class SessionMemoire:
    """Session minimale : une recharge et des soldes en mémoire."""

    def __init__(self, recharge):
        self.recharge, self.soldes, self.commits = recharge, {}, 0
        self.info = {"espace": ESPACE}

    async def scalar(self, requete):
        return self.recharge

    async def get(self, modele, cle, with_for_update=False):
        return self.soldes.get(cle["fournisseur"] if isinstance(cle, dict) else cle)

    async def merge(self, credit):
        self.soldes[credit.fournisseur] = credit

    def add(self, credit):
        self.soldes[credit.fournisseur] = credit

    async def commit(self):
        self.commits += 1


def test_recharge_creditee_une_seule_fois(monkeypatch):
    monkeypatch.setattr(credits, "settings", lambda: reglages())
    recharge = Recharge(id=uuid.uuid4(), fournisseur="gemini", montant_eur=25.0, statut="en_attente", stripe_session="cs_1", espace_id=ESPACE)
    session = SessionMemoire(recharge)

    async def scenario():
        await credits.crediter(session, recharge.id, "cs_1")  # webhook
        await credits.crediter(session, recharge.id, "cs_1")  # retour du client, juste après
        assert await credits.crediter(session, recharge.id, "cs_autre") is None

    asyncio.run(scenario())
    credit = session.soldes["gemini"]
    assert (credit.solde_eur, credit.reference_eur, credit.total_recharge_eur) == (25.0, 25.0, 25.0)
    assert recharge.statut == "payee"


def test_decompte_peut_passer_sous_zero(monkeypatch):
    monkeypatch.setattr(credits, "settings", lambda: reglages())
    session = SessionMemoire(None)
    session.soldes["claude"] = Credit(fournisseur="claude", solde_eur=0.5, reference_eur=10, total_recharge_eur=10)
    asyncio.run(credits.decompter(session, "claude", 0.8))
    assert session.soldes["claude"].solde_eur == pytest.approx(-0.3)


def test_sans_cle_stripe_rien_n_est_decompte(monkeypatch):
    monkeypatch.setattr(credits, "settings", lambda: reglages(stripe_secret_key=""))
    session = SessionMemoire(None)
    asyncio.run(credits.decompter(session, "claude", 1.0))
    assert session.soldes == {}
    with pytest.raises(credits.ErreurPaiement, match="pas encore activées"):
        asyncio.run(credits.creer_paiement(session, "claude", "Claude", 10))


def test_creation_du_paiement_stripe(monkeypatch):
    monkeypatch.setattr(credits, "settings", lambda: reglages())
    envoye = {}

    def repondre(requete: httpx.Request):
        envoye["url"], envoye["corps"] = str(requete.url), requete.content.decode()
        envoye["auth"] = requete.headers["authorization"]
        return httpx.Response(200, json={"id": "cs_test_9", "url": "https://checkout.stripe.com/c/pay/cs_test_9"})

    vrai_client = httpx.AsyncClient
    monkeypatch.setattr(credits.httpx, "AsyncClient",
                        lambda **kw: vrai_client(transport=httpx.MockTransport(repondre), **kw))

    class Session(SessionMemoire):
        async def flush(self):
            self.ajoutee.id = uuid.uuid4()

        def add(self, objet):
            self.ajoutee = objet

    session = Session(None)
    url = asyncio.run(credits.creer_paiement(session, "deepseek", "DeepSeek", 25))
    assert url.startswith("https://checkout.stripe.com/")
    assert envoye["url"].endswith("/v1/checkout/sessions") and envoye["auth"] == "Bearer sk_test_123"
    assert "unit_amount%5D=2500" in envoye["corps"] and "currency%5D=eur" in envoye["corps"]
    assert session.ajoutee.stripe_session == "cs_test_9" and session.commits == 1
    with pytest.raises(credits.ErreurPaiement, match="entre 5 et 500"):
        asyncio.run(credits.creer_paiement(session, "deepseek", "DeepSeek", 1000))


def test_bascule_sur_un_modele_qui_a_du_credit(monkeypatch):
    joues = []

    async def compatible(fournisseur, *a, **kw):
        joues.append(fournisseur)
        return "texte"

    async def claude(*a, **kw):
        joues.append("claude")
        return "texte"

    monkeypatch.setattr(generation, "simule", lambda: False)
    monkeypatch.setattr(generation, "disponible", lambda f: True)
    monkeypatch.setattr(generation, "appeler_compatible", compatible)
    monkeypatch.setattr(generation, "appeler_claude", claude)

    async def gemini(*a, **kw):
        joues.append("gemini")
        return "texte"

    monkeypatch.setattr(generation, "appeler_gemini", gemini)

    async def simulation():
        return ""

    jeton = credits.AUTORISES.set({"gemini"})
    try:
        assert asyncio.run(generation.jouer("claude", "s", "c", simulation)) == ("texte", "gemini")
        credits.AUTORISES.set(set())
        with pytest.raises(generation.ErreurDefinitive, match="Plus de crédit"):
            asyncio.run(generation.jouer("claude", "s", "c", simulation))
    finally:
        credits.AUTORISES.reset(jeton)
    assert asyncio.run(generation.jouer("claude", "s", "c", simulation)) == ("texte", "claude")
    assert joues == ["gemini", "claude"]
