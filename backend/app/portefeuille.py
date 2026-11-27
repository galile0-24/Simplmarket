"""Portefeuille du client et rapport de rentabilité (phase de test, sans paiement en ligne).

Les versements sont saisis à la main. Les dépenses sont calculées :
- IA : coût réel des appels aux modèles (table de consommation), converti en euros ;
- publicité : dépense réelle des campagnes Meta créées par Simplmarket, relevée chez Meta mois par mois ;
- et les dépenses ajoutées à la main (une publicité lancée hors de Simplmarket, par exemple).
Solde = versements − dépenses. Le rapport met en face ce qui a été produit (missions, publications, e-mails,
campagnes) pour mesurer le coût réel du service.
"""
import csv
import io
import logging
from datetime import date

from sqlalchemy import func, select

from . import reseaux
from .config import settings
from .db import CampagneAds, ConnexionReseau, Consommation, Job, MouvementPortefeuille, Proposition, Publication, cle_espace

log = logging.getLogger(__name__)


def mois_de(jour: date) -> str:
    return f"{jour.year:04d}-{jour.month:02d}"


async def depenses_ia(session) -> dict[str, float]:
    """Coût de l'IA par mois, en euros (les tests de charge ne comptent pas)."""
    mois = func.to_char(Consommation.cree_le, "YYYY-MM")
    lignes = (await session.execute(
        select(mois, func.coalesce(func.sum(Consommation.cout_usd), 0))
        .where(Consommation.source != "test de charge").group_by(mois)
    )).all()
    return {m: round(float(usd) * settings().taux_usd_eur, 2) for m, usd in lignes}


async def depenses_pub(session) -> tuple[dict[str, float], bool]:
    """Dépense réelle des campagnes Meta par mois, et vrai si une campagne n'a pas pu être relue."""
    campagnes = (await session.scalars(select(CampagneAds).where(CampagneAds.plateforme == "meta"))).all()
    if not campagnes:
        return {}, False
    connexion = await session.get(ConnexionReseau, cle_espace(session, plateforme="meta"))
    if connexion is None:
        return {}, True
    total: dict[str, float] = {}
    incomplet = False
    for c in campagnes:
        try:
            for mois, montant in (await reseaux.meta_depenses_par_mois(connexion.jeton, c.ressource)).items():
                total[mois] = round(total.get(mois, 0.0) + montant, 2)
        except reseaux.ErreurReseau as e:
            log.info("Dépense de la campagne %s illisible : %s", c.ressource, e)
            incomplet = True
    return total, incomplet


async def _par_mois(session, colonne, *conditions) -> dict[str, int]:
    mois = func.to_char(colonne, "YYYY-MM")
    requete = select(mois, func.count()).group_by(mois)
    for condition in conditions:
        requete = requete.where(condition)
    return {m: n for m, n in (await session.execute(requete)).all()}


async def rapport(session) -> dict:
    """Mois par mois : argent versé, dépensé (IA, publicité, autre), et ce que ça a produit."""
    mouvements = (await session.scalars(select(MouvementPortefeuille).order_by(MouvementPortefeuille.jour))).all()
    ia = await depenses_ia(session)
    pub, pub_incomplete = await depenses_pub(session)
    missions = await _par_mois(session, Job.cree_le, Job.origine == "chat", Job.statut == "termine")
    publications = await _par_mois(session, Publication.publiee_le, Publication.statut == "publiee")
    campagnes = await _par_mois(session, CampagneAds.cree_le, CampagneAds.plateforme != "brevo")
    emails = await _par_mois(session, CampagneAds.cree_le, CampagneAds.plateforme == "brevo")
    approuvees = await _par_mois(session, Proposition.updated_at, Proposition.statut.in_(("approuvee", "appliquee")))

    tous = set(ia) | set(pub) | set(missions) | set(publications) | set(campagnes) | {mois_de(m.jour) for m in mouvements}
    lignes = []
    for mois in sorted(tous):
        verse = sum(m.montant for m in mouvements if m.type == "versement" and mois_de(m.jour) == mois)
        manuelles = {cat: sum(m.montant for m in mouvements
                              if m.type == "depense" and m.categorie == cat and mois_de(m.jour) == mois)
                     for cat in ("ia", "pub", "autre")}
        depense_ia = round(ia.get(mois, 0.0) + manuelles["ia"], 2)
        depense_pub = round(pub.get(mois, 0.0) + manuelles["pub"], 2)
        total = round(depense_ia + depense_pub + manuelles["autre"], 2)
        n_missions, n_publications = missions.get(mois, 0), publications.get(mois, 0)
        lignes.append({
            "mois": mois, "verse": round(verse, 2), "ia": depense_ia, "pub": depense_pub,
            "autre": round(manuelles["autre"], 2), "total": total,
            "missions": n_missions, "publications": n_publications, "campagnes": campagnes.get(mois, 0),
            "emails": emails.get(mois, 0), "propositions_approuvees": approuvees.get(mois, 0),
            "cout_ia_par_mission": round(depense_ia / n_missions, 2) if n_missions else None,
            "cout_par_publication": round(total / n_publications, 2) if n_publications else None,
        })
    verse = round(sum(l["verse"] for l in lignes), 2)
    depense = round(sum(l["total"] for l in lignes), 2)
    return {
        "verse": verse, "depense": depense, "solde": round(verse - depense, 2),
        "ia": round(sum(l["ia"] for l in lignes), 2), "pub": round(sum(l["pub"] for l in lignes), 2),
        "autre": round(sum(l["autre"] for l in lignes), 2),
        "actif": any(m.type == "versement" for m in mouvements), "pub_incomplete": pub_incomplete,
        "mois": list(reversed(lignes)),
        "mouvements": [{"id": str(m.id), "type": m.type, "categorie": m.categorie, "montant": m.montant,
                        "libelle": m.libelle, "jour": m.jour.isoformat()} for m in reversed(mouvements)],
    }


COLONNES = [("mois", "Mois"), ("verse", "Versé (€)"), ("ia", "IA (€)"), ("pub", "Publicité (€)"),
            ("autre", "Autre (€)"), ("total", "Total dépensé (€)"), ("missions", "Missions"),
            ("publications", "Publications"), ("campagnes", "Campagnes pub"), ("emails", "Campagnes e-mail"),
            ("propositions_approuvees", "Propositions approuvées"), ("cout_ia_par_mission", "Coût IA par mission (€)"),
            ("cout_par_publication", "Coût total par publication (€)")]


def en_csv(r: dict) -> str:
    """Le rapport pour un tableur (séparateur « ; » et virgule décimale, comme Excel en français)."""
    sortie = io.StringIO()
    ecrivain = csv.writer(sortie, delimiter=";")
    ecrivain.writerow([titre for _, titre in COLONNES])
    for ligne in reversed(r["mois"]):
        ecrivain.writerow(["" if ligne[cle] is None else str(ligne[cle]).replace(".", ",") for cle, _ in COLONNES])
    ecrivain.writerow([])
    ecrivain.writerow(["Total versé", str(r["verse"]).replace(".", ",")])
    ecrivain.writerow(["Total dépensé", str(r["depense"]).replace(".", ",")])
    ecrivain.writerow(["Solde", str(r["solde"]).replace(".", ",")])
    return "﻿" + sortie.getvalue()
