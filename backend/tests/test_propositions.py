"""Propositions de la semaine : budget, génération, tri, modification, refus et approbation.

Les tests de bout en bout utilisent une vraie base PostgreSQL vide, indiquée par TEST_DATABASE_URL
(ignorés sinon), par exemple :
  docker run -d --rm -p 55432:5432 -e POSTGRES_PASSWORD=t postgres:16-alpine
  TEST_DATABASE_URL=postgresql+asyncpg://postgres:t@localhost:55432/postgres python -m pytest tests
"""
import asyncio
import os
import uuid
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app import propositions
from app.apercu import Publication
from app.propositions import ErreurBudget, verifier_budget


def test_budget_au_dessus_du_solde_refuse_avec_un_message_clair():
    with pytest.raises(ErreurBudget, match=r"dépasse votre solde publicitaire disponible \(50.00 €\)"):
        verifier_budget(100, 7, 50, "meta")


def test_budget_quotidien_sous_le_minimum_de_la_plateforme():
    with pytest.raises(ErreurBudget, match=r"minimum de la plateforme \(1.00 € par jour\)"):
        verifier_budget(5, 7, 50, "meta")
    # 50 € sur 2 jours : 25 € par jour, dans le solde.
    verifier_budget(50, 2, 50, "meta")
    verifier_budget(None, None, 0, "meta")


def test_portee_et_semaine():
    bas, haut = propositions.portee(50, 2, "meta")
    assert 0 < bas < haut
    assert propositions.portee(100, 7)[0] > bas
    assert propositions.lundi(date(2026, 11, 26)) == date(2026, 11, 23)
    assert propositions.lundi(date(2026, 11, 23)) == date(2026, 11, 23)


def test_experts_concernes_selon_les_comptes():
    assert propositions.experts_concernes([], False) == ["seo", "contenu"]
    assert propositions.experts_concernes(["meta"], True) == ["social", "ads", "seo", "contenu"]


def test_extraction_structuree_vers_propositions():
    e = propositions._vers_extraction({"propositions": [{
        "titre": "Réel", "description": "d", "priorite": 0, "type": "campagne_sponsorisee", "plateforme": "instagram",
        "titre_contenu": None, "texte": "Coulisses", "hashtags": ["a"], "budget_propose": 100, "duree_proposee": 7,
    }, {
        "titre": "Article", "description": "", "priorite": 4, "type": "article", "plateforme": "google",
        "titre_contenu": "FAQ", "texte": "...", "hashtags": [], "budget_propose": None, "duree_proposee": None,
    }]})
    reel, article = e.propositions
    assert reel.priorite == 1 and reel.contenu.type == "social" and reel.contenu.plateforme == "instagram"
    assert article.contenu.type == "article" and article.contenu.plateforme is None and article.contenu.titre == "FAQ"


def test_exemples_de_demo_dont_le_reel_a_100_euros():
    reel = propositions.exemples("social").propositions[0]
    assert (reel.type, reel.budget_propose, reel.duree_proposee) == ("campagne_sponsorisee", 100, 7)


# --- Bout en bout, sur PostgreSQL -----------------------------------------------------------------

URL = os.environ.get("TEST_DATABASE_URL")
avec_base = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL absent")


class File:
    def __init__(self):
        self.taches = []

    async def enqueue_job(self, *args, **kw):
        self.taches.append(args)


def requete(file):
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(file=file)))


async def _scenario():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app import api
    from app.db import Espace, Job, Marque, initialiser

    moteur = create_async_engine(URL)
    await initialiser(moteur)
    sessions = async_sessionmaker(moteur, expire_on_commit=False)
    espace = uuid.uuid4()
    async with sessions(info={"systeme": True}) as s:
        s.add(Espace(id=espace, nom="Boulangerie Essai"))
        await s.commit()
    file = File()
    async with sessions(info={"espace": espace}) as s:
        s.add(Marque(espace_id=espace, nom="Boulangerie Essai", site="https://essai.fr", budget_pub_mensuel_eur=50))
        await s.commit()

        # Première visite de la semaine : la génération est lancée une seule fois, par le graphe (missions).
        assert await api.lister_propositions(requete(file), "courante", s) == []
        jobs = (await s.scalars(api.select(Job).where(Job.origine == propositions.ORIGINE))).all()
        assert {j.agent for j in jobs} == {"seo", "contenu"} and len(file.taches) == 2
        await api.lister_propositions(requete(file), "courante", s)
        assert len(file.taches) == 2

        # Le livrable relu de l'expert devient ses propositions (mode démo).
        social = Job(demande="x", agent="social", origine=propositions.ORIGINE, pod_api="t",
                     cree_le=datetime.now(timezone.utc), resultat="...")
        assert await propositions.enregistrer(s, social) == 3
        await s.commit()
        liste = await api.lister_propositions(requete(file), "courante", s)
        assert [p.priorite for p in liste] == sorted(p.priorite for p in liste)
        reel = liste[0]
        assert reel.budget_propose == 100 and reel.duree_proposee == 7 and reel.portee

        # 100 € > 50 € de solde : refusé, à la modification comme à l'approbation.
        with pytest.raises(HTTPException) as e:
            await api.approuver_proposition(reel.id, requete(file), s)
        assert e.value.status_code == 422 and "dépasse" in e.value.detail
        with pytest.raises(HTTPException) as e:
            await api.modifier_proposition(reel.id, api.ModificationProposition(budget_propose=100, duree_proposee=7), s)
        assert e.value.status_code == 422

        # 50 € sur 2 jours : accepté, puis l'approbation réserve le budget.
        modifiee = await api.modifier_proposition(
            reel.id, api.ModificationProposition(budget_propose=50, duree_proposee=2,
                                                 contenu=api.ModificationPublication(texte="Nos coulisses !")), s)
        assert (modifiee.statut, modifiee.contenu.texte) == ("modifiee", "Nos coulisses !")
        # Photo du client jointe à la proposition : elle suit la mission créée à l'approbation.
        from app.db import Media
        photo = Media(nom="coulisses.jpg", taille=10, largeur=1, hauteur=1, cle="x/photo.jpg", jeton=uuid.uuid4().hex)
        s.add(photo)
        await s.commit()
        avec_photo = await api.modifier_proposition(reel.id, api.ModificationProposition(media_id=photo.id), s)
        assert avec_photo.media_id == photo.id
        approuvee = await api.approuver_proposition(reel.id, requete(file), s)
        assert (await s.get(Media, photo.id)).job_id == approuvee.job_id
        assert approuvee.budget_reserve == 50 and approuvee.job_id and approuvee.conversation_id
        assert approuvee.statut == "approuvee" and "Budget réservé" in approuvee.resultat
        assert (await api.lire_budget_pub(s))["disponible"] == 0
        mission = await s.get(Job, approuvee.job_id)
        assert mission.approuve and mission.origine == "chat" and "Nos coulisses" in mission.resultat

        # Plus de solde : une autre dépense est refusée ; une proposition sans budget passe.
        with pytest.raises(HTTPException):
            await api.approuver_proposition(reel.id, requete(file), s)
        post = liste[1]
        refusee = await api.refuser_proposition(post.id, s)
        assert refusee.statut == "refusee"
        with pytest.raises(HTTPException) as e:
            await api.approuver_proposition(post.id, requete(file), s)
        assert e.value.status_code == 409
    await moteur.dispose()


@avec_base
def test_bout_en_bout_sur_postgres(monkeypatch):
    monkeypatch.setattr(propositions, "simule", lambda: True)
    asyncio.run(_scenario())


def test_contenu_des_propositions_reprend_le_format_des_publications():
    assert Publication(type="social", texte="x").fiche is None
