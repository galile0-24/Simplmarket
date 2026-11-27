"""Portefeuille rempli à la main et rapport de rentabilité (base PostgreSQL : TEST_DATABASE_URL)."""
import asyncio
import os
import uuid
from datetime import date, datetime, timezone

import pytest

from app import portefeuille

URL = os.environ.get("TEST_DATABASE_URL")


def test_csv_pour_excel_en_francais():
    r = {"verse": 500.0, "depense": 12.34, "solde": 487.66, "mois": [{
        "mois": "2026-11", "verse": 500.0, "ia": 2.34, "pub": 10.0, "autre": 0.0, "total": 12.34, "missions": 3,
        "publications": 2, "campagnes": 1, "emails": 0, "propositions_approuvees": 1, "cout_ia_par_mission": 0.78,
        "cout_par_publication": 6.17}]}
    csv = portefeuille.en_csv(r)
    assert csv.startswith("﻿Mois;Versé (€)")
    assert "2026-11;500,0;2,34;10,0;0,0;12,34;3;2;1;0;1;0,78;6,17" in csv
    assert "Solde;487,66" in csv


@pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL absent")
def test_portefeuille_versements_depenses_et_blocage():
    async def scenario():
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app import abonnement, api, propositions
        from app.db import Consommation, Espace, Job, Marque, initialiser

        moteur = create_async_engine(URL)
        await initialiser(moteur)
        sessions = async_sessionmaker(moteur, expire_on_commit=False)
        espace = uuid.uuid4()
        async with sessions(info={"systeme": True}) as s:
            s.add(Espace(id=espace, nom="Essai portefeuille"))
            await s.commit()
        async with sessions(info={"espace": espace}) as s:
            s.add(Marque(espace_id=espace, nom="Essai", budget_pub_mensuel_eur=450, budget_ia_mensuel_eur=50))
            await s.commit()
            # Sans versement, le portefeuille n'intervient pas.
            assert (await portefeuille.rapport(s))["actif"] is False
            assert (await propositions.solde(s))["disponible"] == 450

            r = await api.ajouter_mouvement(api.MouvementEntree(montant=100, libelle="Lancement"), s)
            assert (r["verse"], r["solde"], r["actif"]) == (100, 100, True)
            job = Job(demande="x", agent="social", origine="chat", statut="termine", pod_api="t")
            s.add(job)
            await s.flush()
            s.add(Consommation(source="mission", job_id=job.id, fournisseur="claude", modele="claude-haiku-5-5",
                               tokens_entree=1, tokens_sortie=1, cout_usd=10.0))
            await s.commit()
            r = await api.ajouter_mouvement(api.MouvementEntree(type="depense", categorie="pub", montant=30,
                                                                libelle="Boost hors Simplmarket"), s)
            mois = r["mois"][0]
            assert mois["ia"] == pytest.approx(10 * 0.92, abs=0.01) and mois["pub"] == 30 and mois["missions"] == 1
            assert r["solde"] == pytest.approx(100 - 9.2 - 30, abs=0.01)
            # Le solde du portefeuille plafonne la publicité proposée.
            assert (await propositions.solde(s))["disponible"] == pytest.approx(60.8, abs=0.01)

            # Portefeuille vide : missions en pause, avec un message clair.
            await api.ajouter_mouvement(api.MouvementEntree(type="depense", categorie="autre", montant=61), s)
            etat = await abonnement.utilisation(s)
            assert etat["mode"] == "pause" and etat["portefeuille_vide"]
            assert "portefeuille est vide" in abonnement.message_pause(etat["renouvellement"], True)
            assert (await propositions.solde(s))["disponible"] == 0
        await moteur.dispose()

    asyncio.run(scenario())
