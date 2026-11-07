"""Boîte de réception : webhook Meta (signature et lecture), dates des réseaux, isolation par client.

Lancement : python -m pytest tests
"""
import hashlib
import hmac
import json
from datetime import timezone

from sqlalchemy import select

from app import auth
from app.boite import _date, lire_webhook_meta, signature_valide
from app.db import Locataire, MessageEntrant, touche_locataire

PAGE, IG = "111", "222"


def test_signature():
    corps = json.dumps({"object": "page"}).encode()
    bonne = "sha256=" + hmac.new(b"secret", corps, hashlib.sha256).hexdigest()
    assert signature_valide("secret", corps, bonne)
    assert not signature_valide("autre", corps, bonne)
    assert not signature_valide("secret", corps + b" ", bonne)
    assert not signature_valide("secret", corps, None)
    # Sans secret configuré, rien n'est accepté.
    assert not signature_valide("", corps, bonne)


def test_commentaire_facebook():
    donnees = {"object": "page", "entry": [{"id": PAGE, "time": 1_790_000_000, "changes": [
        {"field": "feed", "value": {"item": "comment", "verb": "add", "comment_id": "c1", "message": "Prix ?",
                                    "from": {"id": "9", "name": "Sophie"}, "created_time": 1_790_000_000}},
        # Réponse de la page elle-même : ignorée.
        {"field": "feed", "value": {"item": "comment", "verb": "add", "comment_id": "c2", "message": "Merci",
                                    "from": {"id": PAGE, "name": "Boulangerie"}}},
        # Like et suppression : ignorés.
        {"field": "feed", "value": {"item": "reaction", "verb": "add"}},
        {"field": "feed", "value": {"item": "comment", "verb": "remove", "comment_id": "c1"}},
    ]}]}
    [(compte, e)] = lire_webhook_meta(donnees)
    assert compte == PAGE
    assert (e["plateforme"], e["type"], e["id"], e["auteur"], e["texte"]) == ("facebook", "commentaire", "c1", "Sophie", "Prix ?")


def test_commentaire_instagram_et_messages():
    donnees = {"object": "instagram", "entry": [{"id": IG, "time": 1_790_000_000, "changes": [
        {"field": "comments", "value": {"id": "ig1", "text": "Trop beau", "from": {"id": "5", "username": "lea"}}},
    ], "messaging": [
        {"sender": {"id": "77"}, "recipient": {"id": IG}, "timestamp": 1_790_000_000_000, "message": {"text": "Ouvert dimanche ?"}},
        # Copie d'un message envoyé par l'entreprise : ignorée.
        {"sender": {"id": IG}, "recipient": {"id": "77"}, "message": {"text": "Oui", "is_echo": True}},
        # Accusé de lecture (pas de message) : ignoré.
        {"sender": {"id": "77"}, "read": {"watermark": 1}},
    ]}]}
    elements = [e for _, e in lire_webhook_meta(donnees)]
    assert [(e["plateforme"], e["type"], e["id"]) for e in elements] == [
        ("instagram", "commentaire", "ig1"), ("instagram", "message", "77")]
    assert elements[0]["auteur"] == "@lea"


def test_objet_inconnu_ignore():
    assert lire_webhook_meta({"object": "user", "entry": [{"id": "1"}]}) == []
    assert lire_webhook_meta({}) == []


def test_dates_des_reseaux():
    assert _date(1_790_000_000).year == _date(1_790_000_000_000).year == 2026
    assert _date("2026-11-06T10:00:00+0000").tzinfo is not None
    assert _date("2026-11-06T10:00:00Z").hour == 10
    assert _date("pas une date").tzinfo == timezone.utc
    assert _date(None).tzinfo == timezone.utc


def test_boite_isolee_par_client():
    assert issubclass(MessageEntrant, Locataire)
    assert touche_locataire(select(MessageEntrant).where(MessageEntrant.statut == "a_traiter"))


def test_webhook_public_mais_boite_privee():
    assert auth.publique("/reseaux/meta/webhook")
    for chemin in ("/boite", "/boite/statut", "/boite/actualiser"):
        assert not auth.publique(chemin)
