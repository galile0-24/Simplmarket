"""Boîte de réception : commentaires et messages privés gardés en base, pour qu'aucun ne se perde.

- Arrivée : en direct par le webhook Meta, et par une relève régulière du worker (LinkedIn, et filet de sécurité
  pour Meta). Plus aucun appel aux réseaux depuis l'écran du client.
- Pas de doublon : un commentaire est enregistré une fois ; une conversation privée garde son dernier message.
- Statuts : à traiter, traité (répondu), ignoré. Le client avance dans sa liste au lieu de tout revoir.
- Quota par client et par jour : un compte inondé de spam ne remplit pas la base.
"""
import hashlib
import hmac
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert

from . import reseaux
from .config import settings
from .db import ConnexionReseau, MessageEntrant, espace_de
from .diffusion import EXEMPLES, connexion
from .reseaux import ErreurReseau

log = logging.getLogger(__name__)

STATUTS = ("a_traiter", "traite", "ignore")
# Relève manuelle (bouton « Actualiser ») : au plus une par minute et par client.
INTERVALLE_ACTUALISATION = 60


def _date(valeur) -> datetime:
    """Date d'un réseau : horodatage (secondes ou millisecondes) ou ISO 8601 ; maintenant à défaut."""
    try:
        if isinstance(valeur, (int, float)):
            return datetime.fromtimestamp(valeur / 1000 if valeur > 1e11 else valeur, timezone.utc)
        if isinstance(valeur, str) and valeur:
            date = datetime.fromisoformat(valeur.replace("Z", "+00:00"))
            return date if date.tzinfo else date.replace(tzinfo=timezone.utc)
    except (ValueError, OverflowError, OSError):
        pass
    return datetime.now(timezone.utc)


def _debut_du_jour() -> datetime:
    return datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


async def recus_aujourdhui(session) -> int:
    return await session.scalar(
        select(func.count()).select_from(MessageEntrant).where(MessageEntrant.recu_le >= _debut_du_jour())
    ) or 0


async def enregistrer(session, elements: list[dict]) -> int:
    """Enregistre les éléments lus sur les réseaux ; renvoie le nombre d'éléments nouveaux ou ravivés.

    Au-delà du quota du jour, les éléments les plus anciens sont laissés de côté.
    """
    espace = espace_de(session)
    if espace is None or not elements:
        return 0
    place = settings().boite_quota_jour - await recus_aujourdhui(session)
    if place <= 0:
        log.warning("Boîte de l'espace %s : quota du jour atteint, %d éléments écartés", espace, len(elements))
        return 0
    elements = sorted(elements, key=lambda e: _date(e.get("date")), reverse=True)[:place]

    lignes = [{
        "id": uuid.uuid4(), "espace_id": espace, "plateforme": e["plateforme"], "type": e["type"],
        "id_externe": str(e["id"]), "auteur": (e.get("auteur") or "")[:200], "texte": (e.get("texte") or "")[:5000],
        "contexte": (e.get("contexte") or "")[:200], "lien": e.get("lien"), "date": _date(e.get("date")),
        "statut": "a_traiter",
    } for e in elements if e.get("id")]
    # Un même lot peut contenir deux fois la même conversation : on garde la plus récente.
    uniques = {}
    for ligne in lignes:
        uniques.setdefault((ligne["plateforme"], ligne["type"], ligne["id_externe"]), ligne)
    if not uniques:
        return 0
    requete = insert(MessageEntrant).values(list(uniques.values()))
    nouveau = requete.excluded
    requete = requete.on_conflict_do_update(
        constraint="uq_message_entrant",
        # Seul un message plus récent ravive une ligne existante (nouveau message privé du même auteur).
        set_={"texte": nouveau.texte, "date": nouveau.date, "auteur": nouveau.auteur, "statut": "a_traiter"},
        where=MessageEntrant.date < nouveau.date,
    ).returning(MessageEntrant.id)
    return len((await session.execute(requete)).all())


async def relever(session) -> list[str]:
    """Lit les comptes connectés du client et enregistre ce qui est arrivé ; renvoie les erreurs à afficher."""
    erreurs, elements = [], []
    try:
        c = await connexion(session, "meta", exiger=False)
        if c and c.donnees.get("page_id"):
            elements += await reseaux.meta_boite(c.donnees)
    except (ErreurReseau, KeyError) as e:
        erreurs.append(str(e))
    try:
        c = await connexion(session, "linkedin", exiger=False)
        if c and c.donnees.get("organisation"):
            elements += await reseaux.linkedin_boite(c.donnees, c.jeton)
    except (ErreurReseau, KeyError) as e:
        erreurs.append(str(e))
    await enregistrer(session, elements)
    await session.commit()
    return erreurs


async def releve_manuelle(session, redis) -> None:
    """Bouton « Actualiser » : une relève tout de suite, au plus une fois par minute et par client."""
    espace = espace_de(session)
    if not await redis.set(f"boite-releve:{espace}", "1", nx=True, ex=INTERVALLE_ACTUALISATION):
        return
    erreurs = await relever(session)
    await redis.set(f"boite-erreurs:{espace}", json.dumps(erreurs), ex=86400)


async def a_des_comptes(session) -> bool:
    return bool(await session.scalar(
        select(func.count()).select_from(ConnexionReseau).where(ConnexionReseau.plateforme.in_(("meta", "linkedin")))
    ))


async def lire(session, redis, statut: str, plateforme: str | None, page: int, par_page: int, demo: bool) -> dict:
    espace = espace_de(session)
    if not await a_des_comptes(session) and demo:
        maintenant = datetime.now(timezone.utc)
        exemples = [{**e, "date": (maintenant - timedelta(hours=i + 1)).isoformat(), "lien": None, "exemple": True,
                     "cle": None, "statut": "a_traiter"} for i, e in enumerate(EXEMPLES)]
        if plateforme:
            exemples = [e for e in exemples if e["plateforme"] == plateforme]
        return {"elements": exemples if statut == "a_traiter" else [], "erreurs": [], "exemples": True,
                "compteurs": {"a_traiter": len(exemples), "traite": 0, "ignore": 0}, "suite": False,
                "quota_atteint": False}

    # Première visite : rien n'est encore en base, on relève tout de suite.
    if not await session.scalar(select(func.count()).select_from(MessageEntrant)):
        await releve_manuelle(session, redis)

    filtre = [MessageEntrant.plateforme == plateforme] if plateforme else []
    compteurs = dict.fromkeys(STATUTS, 0)
    for s, n in (await session.execute(
        select(MessageEntrant.statut, func.count()).where(*filtre).group_by(MessageEntrant.statut)
    )).all():
        compteurs[s] = n
    lignes = (await session.scalars(
        select(MessageEntrant).where(MessageEntrant.statut == statut, *filtre)
        .order_by(MessageEntrant.date.desc(), MessageEntrant.id).offset(page * par_page).limit(par_page + 1)
    )).all()
    erreurs = json.loads(await redis.get(f"boite-erreurs:{espace}") or "[]")
    return {
        "elements": [{
            "cle": str(m.id), "plateforme": m.plateforme, "type": m.type, "id": m.id_externe, "auteur": m.auteur,
            "texte": m.texte, "date": m.date.isoformat(), "contexte": m.contexte, "lien": m.lien,
            "exemple": False, "statut": m.statut,
        } for m in lignes[:par_page]],
        "erreurs": erreurs, "exemples": False, "compteurs": compteurs, "suite": len(lignes) > par_page,
        "quota_atteint": await recus_aujourdhui(session) >= settings().boite_quota_jour,
    }


async def changer_statut(session, cles: list[uuid.UUID], statut: str) -> int:
    resultat = await session.execute(
        update(MessageEntrant).where(MessageEntrant.id.in_(cles)).values(statut=statut)
        .execution_options(synchronize_session=False)
    )
    await session.commit()
    return resultat.rowcount or 0


async def marquer_repondu(session, plateforme: str, type_: str, id_externe: str) -> None:
    await session.execute(
        update(MessageEntrant)
        .where(MessageEntrant.plateforme == plateforme, MessageEntrant.type == type_,
               MessageEntrant.id_externe == id_externe)
        .values(statut="traite").execution_options(synchronize_session=False)
    )
    await session.commit()


# --- Webhook Meta ------------------------------------------------------------------------------------------------


def signature_valide(secret: str, corps: bytes, entete: str | None) -> bool:
    """Meta signe chaque notification avec le secret de l'appli (en-tête X-Hub-Signature-256)."""
    if not secret or not entete or not entete.startswith("sha256="):
        return False
    attendu = hmac.new(secret.encode(), corps, hashlib.sha256).hexdigest()
    return hmac.compare_digest(attendu, entete.removeprefix("sha256="))


def lire_webhook_meta(donnees: dict) -> list[tuple[str, dict]]:
    """Notifications Meta -> (compte qui les reçoit : page Facebook ou compte Instagram, élément de la boîte)."""
    objet = donnees.get("object")
    if objet not in ("page", "instagram"):
        return []
    plateforme = "facebook" if objet == "page" else "instagram"
    resultats: list[tuple[str, dict]] = []
    for entree in donnees.get("entry") or []:
        compte = str(entree.get("id", ""))
        for changement in entree.get("changes") or []:
            v = changement.get("value") or {}
            auteur = v.get("from") or {}
            if str(auteur.get("id", "")) == compte:
                continue  # Réponse de l'entreprise elle-même.
            if objet == "page" and changement.get("field") == "feed" and v.get("item") == "comment" \
                    and v.get("verb") == "add" and v.get("comment_id"):
                resultats.append((compte, {
                    "plateforme": "facebook", "type": "commentaire", "id": v["comment_id"],
                    "auteur": auteur.get("name") or "Visiteur", "texte": v.get("message", ""),
                    "date": v.get("created_time") or entree.get("time"), "contexte": "", "lien": None,
                }))
            elif objet == "instagram" and changement.get("field") == "comments" and v.get("id"):
                resultats.append((compte, {
                    "plateforme": "instagram", "type": "commentaire", "id": v["id"],
                    "auteur": f"@{auteur.get('username', '')}", "texte": v.get("text", ""),
                    "date": entree.get("time"), "contexte": "", "lien": None,
                }))
        for m in entree.get("messaging") or []:
            message = m.get("message") or {}
            expediteur = str((m.get("sender") or {}).get("id", ""))
            if not message or message.get("is_echo") or not expediteur or expediteur == compte:
                continue
            resultats.append((compte, {
                "plateforme": plateforme, "type": "message", "id": expediteur, "auteur": "Client",
                "texte": message.get("text") or "(pièce jointe)", "date": m.get("timestamp"),
                "contexte": "Message privé", "lien": None,
            }))
    return resultats


async def recevoir_webhook_meta(sessions, donnees: dict) -> int:
    """Range chaque notification dans l'espace du client propriétaire de la page ou du compte Instagram."""
    par_compte: dict[str, list[dict]] = {}
    for compte, element in lire_webhook_meta(donnees):
        par_compte.setdefault(compte, []).append(element)
    total = 0
    for compte, elements in par_compte.items():
        async with sessions(info={"systeme": True}) as session:
            espaces = (await session.scalars(select(ConnexionReseau.espace_id).where(
                ConnexionReseau.plateforme == "meta",
                (ConnexionReseau.donnees["page_id"].astext == compte) | (ConnexionReseau.donnees["ig_id"].astext == compte),
            ))).all()
        # Une même page peut être connectée par plusieurs clients (agence et entreprise) : chacun la reçoit.
        for espace in espaces:
            async with sessions(info={"espace": espace}) as session:
                total += await enregistrer(session, elements)
                await session.commit()
    return total
