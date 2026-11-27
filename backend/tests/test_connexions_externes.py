"""Connexion Google / Microsoft / Apple et campagnes e-mail Brevo.

Les tests « relier » utilisent une vraie base PostgreSQL vide (TEST_DATABASE_URL), comme test_propositions.
"""
import asyncio
import base64
import json
import os
import time
import uuid

import httpx
import pytest

from app import auth_externe, brevo
from app.config import settings


@pytest.fixture
def fournisseurs(monkeypatch):
    r = settings()
    monkeypatch.setattr(r, "google_client_id", "id-google")
    monkeypatch.setattr(r, "google_client_secret", "secret")
    monkeypatch.setattr(r, "microsoft_client_id", "id-ms")
    monkeypatch.setattr(r, "microsoft_client_secret", "secret")
    monkeypatch.setattr(r, "apple_client_id", "")
    return r


def jeton(**revendications) -> str:
    charge = base64.urlsafe_b64encode(json.dumps(revendications).encode()).rstrip(b"=").decode()
    return f"e30.{charge}.signature"


def test_fournisseurs_disponibles_et_lien_d_autorisation(fournisseurs):
    assert auth_externe.disponibles() == ["google", "microsoft"]
    url = auth_externe.url_autorisation("google", "etat", "nonce")
    assert "client_id=id-google" in url and "nonce=nonce" in url and "state=etat" in url
    assert "api%2Fauth%2Fexterne%2Fgoogle%2Fretour" in url


def test_jeton_d_identite_verifie(fournisseurs):
    base = {"iss": "https://accounts.google.com", "aud": "id-google", "exp": time.time() + 600, "nonce": "n",
            "sub": "123", "email": "Marie@Dupont.fr", "email_verified": True}
    identite = auth_externe.verifier_jeton("google", auth_externe.lire_jeton(jeton(**base)), "n")
    assert identite == {"sujet": "123", "email": "marie@dupont.fr", "email_verifie": True, "nom": ""}
    for mauvais, motif in (({"nonce": "autre"}, "Nonce"), ({"aud": "autre"}, "autre application"),
                           ({"iss": "https://pirate.example"}, "Émetteur"), ({"exp": time.time() - 3600}, "expiré")):
        with pytest.raises(auth_externe.ErreurExterne, match=motif):
            auth_externe.verifier_jeton("google", {**base, **mauvais}, "n")


def test_adresse_microsoft_jamais_consideree_comme_verifiee(fournisseurs):
    revendications = {"iss": "https://login.microsoftonline.com/9188040d/v2.0", "aud": "id-ms",
                      "exp": time.time() + 600, "nonce": "n", "sub": "abc", "email": "patron@entreprise.fr",
                      "email_verified": True}
    identite = auth_externe.verifier_jeton("microsoft", revendications, "n")
    assert identite["email"] == "patron@entreprise.fr" and identite["email_verifie"] is False


def test_secret_apple_signe_en_es256(monkeypatch):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

    cle = ec.generate_private_key(ec.SECP256R1())
    pem = cle.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()
    r = settings()
    for nom, valeur in (("apple_client_id", "fr.simplmarket.web"), ("apple_team_id", "EQUIPE"),
                        ("apple_key_id", "CLE"), ("apple_private_key", pem.replace("\n", "\\n"))):
        monkeypatch.setattr(r, nom, valeur)
    secret = auth_externe.secret_apple()
    entete, charge, signature = secret.split(".")
    assert json.loads(base64.urlsafe_b64decode(entete + "==")) == {"alg": "ES256", "kid": "CLE"}
    assert auth_externe.lire_jeton(secret)["sub"] == "fr.simplmarket.web"
    brute = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
    der = encode_dss_signature(int.from_bytes(brute[:32], "big"), int.from_bytes(brute[32:], "big"))
    cle.public_key().verify(der, f"{entete}.{charge}".encode(), ec.ECDSA(hashes.SHA256()))
    assert "apple" in auth_externe.disponibles()


URL = os.environ.get("TEST_DATABASE_URL")


@pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL absent")
def test_relier_un_compte_externe():
    async def scenario():
        from sqlalchemy import select
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.auth import hacher
        from app.db import Espace, IdentiteExterne, Utilisateur, initialiser

        moteur = create_async_engine(URL)
        await initialiser(moteur)
        sessions = async_sessionmaker(moteur, expire_on_commit=False)
        suffixe = uuid.uuid4().hex[:8]
        async with sessions(info={"systeme": True}) as s:
            espace = Espace(nom="Existant")
            s.add(espace)
            await s.flush()
            s.add(Utilisateur(email=f"deja-{suffixe}@test.fr", mot_de_passe=hacher("x" * 12), espace_id=espace.id))
            await s.commit()
            espace_id = espace.id

            # Nouvelle adresse : un compte et un espace sont créés, puis le même compte Google s'y reconnecte.
            nouveau = await auth_externe.relier(s, "google", {"sujet": f"g-{suffixe}", "email": f"neuf-{suffixe}@test.fr",
                                                              "email_verifie": True, "nom": "Boulangerie Neuve"})
            await s.commit()
            assert (await s.get(Espace, nouveau.espace_id)).nom == "Boulangerie Neuve"
            encore = await auth_externe.relier(s, "google", {"sujet": f"g-{suffixe}", "email": "change@test.fr",
                                                             "email_verifie": True, "nom": ""})
            assert encore.id == nouveau.id

            # Adresse déjà inscrite : reliée si Google la garantit, refusée sans garantie (Microsoft).
            with pytest.raises(auth_externe.ErreurExterne, match="existant"):
                await auth_externe.relier(s, "microsoft", {"sujet": f"m-{suffixe}", "email": f"deja-{suffixe}@test.fr",
                                                           "email_verifie": False, "nom": ""})
            await s.rollback()
            relie = await auth_externe.relier(s, "google", {"sujet": f"g2-{suffixe}", "email": f"deja-{suffixe}@test.fr",
                                                            "email_verifie": True, "nom": ""})
            await s.commit()
            assert relie.espace_id == espace_id
            liens = (await s.scalars(select(IdentiteExterne).where(IdentiteExterne.utilisateur_id == relie.id))).all()
            assert [l.fournisseur for l in liens] == ["google"]
        await moteur.dispose()

    asyncio.run(scenario())


# --- Brevo ----------------------------------------------------------------------------------------


def test_html_de_l_email_echappe_et_desinscription():
    corps = brevo.en_html("## Nos nouveautés\n\nBonjour **à tous** <script>x</script>\n\n- pain\n- [site](https://a.fr)",
                          "Novembre")
    assert "<h1>Novembre</h1>" in corps and "<h3>Nos nouveautés</h3>" in corps
    assert "<strong>à tous</strong>" in corps and "&lt;script&gt;" in corps and "<script>" not in corps
    assert '<ul><li>pain</li><li><a href="https://a.fr">site</a></li></ul>' in corps
    assert "{{ unsubscribe }}" in corps


@pytest.fixture
def api_brevo(monkeypatch):
    appels, reponses = [], {}

    def repondre(requete: httpx.Request):
        appels.append((requete.method, requete.url.path, json.loads(requete.content) if requete.content else None,
                       requete.headers.get("api-key")))
        return reponses.get((requete.method, requete.url.path), httpx.Response(404, json={"message": "inconnu"}))

    original = httpx.AsyncClient
    monkeypatch.setattr(brevo.httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(repondre), **kw))
    return appels, reponses


def test_campagne_envoyee_tout_de_suite_ou_programmee(api_brevo):
    from datetime import datetime, timezone

    appels, reponses = api_brevo
    reponses[("POST", "/v3/emailCampaigns")] = httpx.Response(201, json={"id": 42})
    reponses[("POST", "/v3/emailCampaigns/42/sendNow")] = httpx.Response(204)
    identifiant = asyncio.run(brevo.creer_campagne("cle", "Nom", "Objet", "<p>x</p>", {"id": "3"}, "7", None))
    assert identifiant == "42"
    creation = appels[0][2]
    assert creation["recipients"] == {"listIds": [7]} and creation["sender"] == {"id": 3} and appels[0][3] == "cle"
    assert appels[1][:2] == ("POST", "/v3/emailCampaigns/42/sendNow")

    appels.clear()
    quand = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)
    asyncio.run(brevo.creer_campagne("cle", "Nom", "Objet", "<p>x</p>", {"id": "3"}, "7", quand))
    assert appels[0][2]["scheduledAt"] == quand.isoformat() and len(appels) == 1


def test_cle_brevo_invalide_message_clair(api_brevo):
    _, reponses = api_brevo
    reponses[("GET", "/v3/account")] = httpx.Response(401, json={"message": "Key not found"})
    with pytest.raises(brevo.ErreurBrevo, match="clé API Brevo n'est pas valable"):
        asyncio.run(brevo.compte("mauvaise"))
