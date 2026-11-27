"""Isolation des clients : chaque requête sur une table client est limitée à l'espace de la session,
et les mots de passe ne sont jamais stockés en clair.

Lancement : python -m pytest tests
"""
import uuid

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects import postgresql

from app import auth
from app.db import (
    AccesSansEspace, Benchmark, Consommation, Credit, Job, Locataire, Marque, Objectif, cle_espace, restreindre,
    touche_locataire,
)

ESPACE = uuid.uuid4()


def sql(requete) -> str:
    return str(restreindre(requete, ESPACE).compile(dialect=postgresql.dialect()))


@pytest.mark.parametrize("requete", [
    select(Job).where(Job.conversation_id == ESPACE),
    # Agrégat dont la table n'apparaît que dans le WHERE : l'ORM seul ne le filtrerait pas.
    select(func.count()).where(Job.origine == "chat"),
    select(func.count()).select_from(Objectif),
    select(Job.agent, func.count()).group_by(Job.agent),
    select(func.coalesce(func.sum(Consommation.cout_usd), 0)).where(Consommation.cree_le > func.now()),
    select(Marque.espace_id).where(Marque.theme_id == "football"),
    delete(Job).where(Job.conversation_id == ESPACE),
    update(Job).where(Job.id == ESPACE).values(approuve=True),
], ids=["entite", "count_where", "count_select_from", "group_by", "somme", "colonne", "delete", "update"])
def test_toute_requete_client_est_filtree(requete):
    assert touche_locataire(requete)
    assert "espace_id = " in sql(requete)


def test_tables_partagees_non_filtrees():
    assert not touche_locataire(select(Benchmark))


def test_toutes_les_tables_client_ont_un_espace():
    for classe in (Job, Marque, Objectif, Credit, Consommation):
        assert issubclass(classe, Locataire) and "espace_id" in classe.__table__.c


def test_cle_espace_exige_un_espace():
    class SansEspace:
        info: dict = {}

    with pytest.raises(AccesSansEspace):
        cle_espace(SansEspace())
    session = type("S", (), {"info": {"espace": ESPACE}})()
    assert cle_espace(session, fournisseur="claude") == {"espace_id": ESPACE, "fournisseur": "claude"}


def test_mot_de_passe_hache_et_verifie():
    stocke = auth.hacher("un mot de passe solide")
    assert "un mot de passe solide" not in stocke and stocke.startswith("scrypt$")
    assert auth.verifier("un mot de passe solide", stocke)
    assert not auth.verifier("un autre mot de passe", stocke)
    # Même mot de passe, sel différent : empreintes différentes.
    assert auth.hacher("un mot de passe solide") != stocke
    assert not auth.verifier("x", "format-invalide")


def test_routes_publiques_limitees():
    assert auth.publique("/auth/connexion") and auth.publique("/stripe/webhook")
    assert auth.publique("/reseaux/meta/retour")
    for chemin in ("/jobs", "/marque", "/facturation", "/google", "/reseaux/meta/connexion", "/jobs/lot"):
        assert not auth.publique(chemin)
