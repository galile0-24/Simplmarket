"""Diffusion sur les réseaux : publications programmées, statistiques et boîte de réception regroupées.

Fait le lien entre les comptes connectés (table connexions_reseaux) et les appels Meta / LinkedIn de reseaux.py.
Les publications sont exécutées par le worker à l'heure prévue.
"""
import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import async_sessionmaker

from . import reseaux
from .config import settings
from .db import ConnexionReseau, Publication, cle_espace
from .reseaux import ErreurReseau

log = logging.getLogger(__name__)

# Réseau de publication -> compte à connecter.
COMPTE_DU_RESEAU = {"facebook": "meta", "instagram": "meta", "linkedin": "linkedin", "tiktok": "tiktok"}
NOMS_RESEAUX = {"facebook": "Facebook", "instagram": "Instagram", "linkedin": "LinkedIn", "tiktok": "TikTok"}


async def connexion(session, plateforme: str, exiger: bool = True) -> ConnexionReseau | None:
    """Le compte connecté, s'il est encore valable ; lève ErreurReseau sinon (si exiger)."""
    c = await session.get(ConnexionReseau, cle_espace(session, plateforme=plateforme))
    if c is None:
        if exiger:
            raise ErreurReseau(f"Aucun compte {reseaux.PLATEFORMES[plateforme]} connecté (onglet Connexions).")
        return None
    if c.expire_le and c.expire_le < datetime.now(timezone.utc) + timedelta(minutes=5):
        # TikTok : le jeton d'accès dure 24 h, il se renouvelle avec le jeton de rafraîchissement (environ un an).
        if plateforme == "tiktok" and c.donnees.get("rafraichissement"):
            nouveau = await reseaux.tiktok_rafraichir(c.donnees["rafraichissement"])
            c.jeton = nouveau["jeton"]
            c.expire_le = datetime.now(timezone.utc) + timedelta(seconds=nouveau["expire_dans"] or 86400)
            c.donnees = {**c.donnees, "rafraichissement": nouveau["rafraichissement"]}
            await session.commit()
            return c
        raise ErreurReseau(f"La connexion {reseaux.PLATEFORMES[plateforme]} a expiré : reconnectez le compte.")
    return c


def pret_a_publier(c: ConnexionReseau | None, reseau: str) -> bool:
    if c is None:
        return False
    if reseau == "facebook":
        return bool(c.donnees.get("page_id"))
    if reseau == "instagram":
        return bool(c.donnees.get("ig_id"))
    if reseau == "tiktok":
        return True
    return bool(c.donnees.get("organisation"))


async def publier(sessions: async_sessionmaker, publication_id: uuid.UUID) -> None:
    """Publie un post programmé ; l'erreur éventuelle est enregistrée pour être montrée au client."""
    async with sessions(info={"systeme": True}) as session:
        p = await session.get(Publication, publication_id)
        if p is None or p.statut != "programmee":
            return
        # La suite (compte connecté) se lit dans l'espace du client de la publication.
        session.info["espace"] = p.espace_id
        try:
            c = await connexion(session, COMPTE_DU_RESEAU[p.plateforme])
            if not pret_a_publier(c, p.plateforme):
                raise ErreurReseau(f"Choisissez le compte {NOMS_RESEAUX[p.plateforme]} à utiliser (onglet Connexions).")
            d = c.donnees
            if p.plateforme == "facebook":
                resultat = await reseaux.facebook_publier(d["page_id"], d["page_jeton"], p.texte, p.image_url or None)
            elif p.plateforme == "instagram":
                resultat = await reseaux.instagram_publier(d["ig_id"], d["page_jeton"], p.texte, p.image_url or None)
            elif p.plateforme == "tiktok":
                resultat = await reseaux.tiktok_publier(c.jeton, p.texte, p.image_url or None,
                                                        settings().tiktok_publication_directe)
            else:
                resultat = await reseaux.linkedin_publier(d["organisation"], c.jeton, p.texte)
        except (ErreurReseau, KeyError) as e:
            log.warning("Publication %s impossible : %s", publication_id, e)
            p.statut, p.erreur = "echec", str(e)
        else:
            # Un brouillon TikTok attend dans l'appli du client : il le publie lui-même.
            p.statut = "envoyee" if resultat.get("brouillon") else "publiee"
            p.lien, p.publiee_le = resultat["lien"], datetime.now(timezone.utc)
        await session.commit()


async def statistiques(session) -> dict:
    plateformes, erreurs = [], []
    for nom, lire in (("meta", _stats_meta), ("linkedin", _stats_linkedin), ("tiktok", _stats_tiktok)):
        try:
            plateformes += await lire(session)
        except ErreurReseau as e:
            erreurs.append(str(e))
    return {"plateformes": plateformes, "erreurs": erreurs}


async def _stats_meta(session) -> list[dict]:
    c = await connexion(session, "meta", exiger=False)
    return await reseaux.meta_statistiques(c.donnees) if c and c.donnees.get("page_id") else []


async def _stats_tiktok(session) -> list[dict]:
    c = await connexion(session, "tiktok", exiger=False)
    return await reseaux.tiktok_statistiques(c.jeton) if c else []


async def _stats_linkedin(session) -> list[dict]:
    c = await connexion(session, "linkedin", exiger=False)
    return await reseaux.linkedin_statistiques(c.donnees, c.jeton) if c and c.donnees.get("organisation") else []


# Démo gratuite sans compte connecté : quelques exemples pour découvrir la boîte de réception.
EXEMPLES = [
    {"plateforme": "facebook", "type": "commentaire", "id": "exemple-1", "auteur": "Sophie M.",
     "texte": "Vous êtes ouverts le dimanche matin ?", "contexte": "Notre nouvelle baguette est arrivée"},
    {"plateforme": "instagram", "type": "message", "id": "exemple-2", "auteur": "@julien.cuisine",
     "texte": "Bonjour, est-ce que vous faites des commandes pour 30 personnes ?", "contexte": "Message privé"},
    {"plateforme": "linkedin", "type": "commentaire", "id": "exemple-3", "auteur": "Membre LinkedIn",
     "texte": "Bravo pour cette belle initiative locale !", "contexte": "Nous recrutons un apprenti"},
]


async def boite(session, demo: bool) -> dict:
    elements, erreurs, connecte = [], [], False
    try:
        c = await connexion(session, "meta", exiger=False)
        if c and c.donnees.get("page_id"):
            connecte = True
            elements += await reseaux.meta_boite(c.donnees)
    except ErreurReseau as e:
        erreurs.append(str(e))
    try:
        c = await connexion(session, "linkedin", exiger=False)
        if c and c.donnees.get("organisation"):
            connecte = True
            elements += await reseaux.linkedin_boite(c.donnees, c.jeton)
    except ErreurReseau as e:
        erreurs.append(str(e))
    if not connecte and demo:
        maintenant = datetime.now(timezone.utc)
        return {"elements": [{**e, "date": (maintenant - timedelta(hours=i + 1)).isoformat(), "lien": None,
                              "exemple": True} for i, e in enumerate(EXEMPLES)],
                "erreurs": erreurs, "exemples": True}
    elements.sort(key=lambda e: e.get("date") or "", reverse=True)
    return {"elements": [{**e, "exemple": False} for e in elements], "erreurs": erreurs, "exemples": False}


async def repondre(session, plateforme: str, type_: str, cible: str, texte: str) -> None:
    if cible.startswith("exemple-"):
        raise ErreurReseau("C'est un exemple de la démo : connectez vos comptes pour répondre à vos vrais clients.")
    c = await connexion(session, COMPTE_DU_RESEAU[plateforme])
    if plateforme == "linkedin":
        await reseaux.linkedin_repondre(c.donnees, c.jeton, cible, texte)
    else:
        await reseaux.meta_repondre(c.donnees, plateforme, type_, cible, texte)
