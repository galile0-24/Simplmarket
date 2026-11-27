"""Comptes clients : inscription, connexion par e-mail et mot de passe, session par cookie.

- Le mot de passe est haché avec scrypt (bibliothèque standard), avec un sel par compte.
- Le cookie contient un jeton aléatoire ; la base n'en garde que l'empreinte SHA-256 : une fuite de la base
  ne permet pas d'ouvrir les sessions.
- Cookie HttpOnly (illisible par JavaScript) et SameSite=Lax (pas envoyé par les formulaires d'un autre site).
- Les tentatives de connexion sont limitées par adresse e-mail et par IP (Redis).
"""
import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from typing import Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select

from .config import settings
from .db import ESPACE_HISTORIQUE, Espace, SessionConnexion, Utilisateur, objectifs_de_depart

COOKIE = "sm_session"
# scrypt : environ 50 ms et 16 Mo par essai, ce qui rend coûteuse une attaque sur une base volée.
N, R, P = 2**14, 8, 1
# Échecs tolérés par quart d'heure : par adresse e-mail, et par IP (plus large : un bureau partage son IP).
ECHECS_EMAIL, ECHECS_IP, FENETRE_ESSAIS = 10, 50, 15 * 60

# Routes ouvertes sans connexion. Les retours OAuth retrouvent le client par le jeton « state » qu'ils portent,
# le webhook Stripe par sa signature.
# La vitrine (page d'accueil publique) lit aussi les agents et l'audit.
PUBLIQUES = {"/info", "/health", "/ready", "/auth/etape", "/auth/inscription", "/auth/connexion",
             "/auth/deconnexion", "/auth/moi", "/stripe/webhook", "/google/retour", "/audit",
             "/audit/fournisseurs", "/reseaux/meta/webhook"}


def hacher(mot_de_passe: str) -> str:
    sel = secrets.token_bytes(16)
    empreinte = hashlib.scrypt(mot_de_passe.encode(), salt=sel, n=N, r=R, p=P, dklen=32)
    return f"scrypt${N}${R}${P}${sel.hex()}${empreinte.hex()}"


def verifier(mot_de_passe: str, stocke: str) -> bool:
    try:
        _, n, r, p, sel, empreinte = stocke.split("$")
        calcule = hashlib.scrypt(mot_de_passe.encode(), salt=bytes.fromhex(sel), n=int(n), r=int(r), p=int(p),
                                 dklen=len(empreinte) // 2)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(calcule.hex(), empreinte)


# Empreinte d'un mot de passe quelconque : une adresse inconnue prend autant de temps qu'une connue,
# ce qui évite de révéler quels e-mails ont un compte.
_LEURRE = hacher(secrets.token_urlsafe(16))


def _empreinte(jeton: str) -> str:
    return hashlib.sha256(jeton.encode()).hexdigest()


def publique(chemin: str) -> bool:
    return chemin in PUBLIQUES or (chemin.startswith("/reseaux/") and chemin.endswith("/retour")) \
        or chemin.startswith("/auth/externe/") \
        or chemin.startswith("/medias/public/")


async def exiger_connexion(request: Request) -> uuid.UUID | None:
    """Dépendance de toutes les routes : renvoie l'espace du client connecté (None sur une route publique)."""
    if hasattr(request.state, "espace"):
        return request.state.espace
    jeton = request.cookies.get(COOKIE)
    utilisateur = None
    if jeton:
        async with request.app.state.sessions() as session:
            ligne = await session.execute(
                select(Utilisateur)
                .join(SessionConnexion, SessionConnexion.utilisateur_id == Utilisateur.id)
                .where(SessionConnexion.empreinte == _empreinte(jeton),
                       SessionConnexion.expire_le > func.now())
            )
            utilisateur = ligne.scalar_one_or_none()
    request.state.utilisateur = utilisateur
    request.state.espace = utilisateur.espace_id if utilisateur else None
    if utilisateur is None and not publique(request.url.path):
        raise HTTPException(401, "Connectez-vous pour continuer")
    return request.state.espace


class Identifiants(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    mot_de_passe: str = Field(min_length=1, max_length=200)

    @field_validator("email")
    @classmethod
    def _minuscules(cls, valeur: str) -> str:
        return valeur.strip().lower()


class Inscription(Identifiants):
    mot_de_passe: str = Field(min_length=10, max_length=200)
    entreprise: str = Field(default="", max_length=200)


class Adresse(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

    @field_validator("email")
    @classmethod
    def _minuscules(cls, valeur: str) -> str:
        return valeur.strip().lower()


class Etape(BaseModel):
    # connexion : un compte existe, on demande le mot de passe ; inscription : on crée l'espace.
    suite: Literal["connexion", "inscription"]


class Moi(BaseModel):
    email: str
    entreprise: str


router = APIRouter(prefix="/auth")


def _cles_essais(request: Request, email: str) -> tuple[str, str]:
    ip = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (request.client.host if request.client else "")
    return f"essais:email:{email}", f"essais:ip:{ip}"


async def _limiter(request: Request, email: str) -> None:
    """Refuse quand cette adresse ou cette IP a accumulé trop d'échecs (ou d'inscriptions) récemment."""
    cle_email, cle_ip = _cles_essais(request, email)
    echecs_email, echecs_ip = await request.app.state.file.mget(cle_email, cle_ip)
    if int(echecs_email or 0) >= ECHECS_EMAIL or int(echecs_ip or 0) >= ECHECS_IP:
        raise HTTPException(429, "Trop de tentatives. Réessayez dans un quart d'heure.")


async def _compter_echec(request: Request, email: str) -> None:
    redis = request.app.state.file
    for cle in _cles_essais(request, email):
        if await redis.incr(cle) == 1:
            await redis.expire(cle, FENETRE_ESSAIS)


async def _ouvrir_session(session, response: Response, utilisateur: Utilisateur) -> None:
    jeton = secrets.token_urlsafe(32)
    duree = timedelta(days=settings().duree_session_jours)
    session.add(SessionConnexion(empreinte=_empreinte(jeton), utilisateur_id=utilisateur.id,
                                 expire_le=datetime.now(timezone.utc) + duree))
    # Ménage : les sessions expirées de ce compte.
    await session.execute(delete(SessionConnexion).where(
        SessionConnexion.utilisateur_id == utilisateur.id, SessionConnexion.expire_le < func.now()))
    await session.commit()
    response.set_cookie(COOKIE, jeton, max_age=int(duree.total_seconds()), httponly=True, samesite="lax",
                        secure=settings().cookie_securise, path="/")


async def _moi(session, utilisateur: Utilisateur) -> Moi:
    espace = await session.get(Espace, utilisateur.espace_id)
    return Moi(email=utilisateur.email, entreprise=espace.nom if espace else "")


@router.post("/etape", response_model=Etape)
async def etape(entree: Adresse, request: Request):
    """Première étape de la fenêtre d'accès : l'adresse saisie a-t-elle déjà un compte ?

    Chaque vérification compte dans la limite de tentatives, ce qui empêche de tester des listes d'adresses.
    """
    await _limiter(request, entree.email)
    await _compter_echec(request, entree.email)
    async with request.app.state.sessions() as session:
        existe = await session.scalar(select(Utilisateur.id).where(Utilisateur.email == entree.email))
    return Etape(suite="connexion" if existe else "inscription")


@router.post("/inscription", response_model=Moi, status_code=201)
async def inscription(entree: Inscription, request: Request, response: Response):
    await _limiter(request, entree.email)
    async with request.app.state.sessions() as session:
        # Chaque inscription compte : une même IP ne peut pas créer des comptes à la chaîne.
        await _compter_echec(request, entree.email)
        if await session.scalar(select(Utilisateur.id).where(Utilisateur.email == entree.email)):
            raise HTTPException(409, "Un compte existe déjà avec cette adresse.")
        # Le tout premier compte reprend les données créées avant l'arrivée des comptes, s'il y en a.
        premier = not await session.scalar(select(func.count()).select_from(Utilisateur))
        historique = premier and await session.get(Espace, ESPACE_HISTORIQUE)
        if historique:
            espace = historique
            espace.nom = entree.entreprise.strip() or espace.nom
        else:
            espace = Espace(nom=entree.entreprise.strip())
            session.add(espace)
            await session.flush()
            session.add_all(objectifs_de_depart(espace.id))
        utilisateur = Utilisateur(email=entree.email, mot_de_passe=hacher(entree.mot_de_passe), espace_id=espace.id)
        session.add(utilisateur)
        await session.flush()
        await _ouvrir_session(session, response, utilisateur)
        return Moi(email=utilisateur.email, entreprise=espace.nom)


@router.post("/connexion", response_model=Moi)
async def connexion(entree: Identifiants, request: Request, response: Response):
    await _limiter(request, entree.email)
    async with request.app.state.sessions() as session:
        utilisateur = await session.scalar(select(Utilisateur).where(Utilisateur.email == entree.email))
        if not verifier(entree.mot_de_passe, utilisateur.mot_de_passe if utilisateur else _LEURRE) or utilisateur is None:
            await _compter_echec(request, entree.email)
            raise HTTPException(401, "Adresse e-mail ou mot de passe incorrect.")
        # Connexion réussie : les essais de cette adresse sont remis à zéro.
        await request.app.state.file.delete(_cles_essais(request, entree.email)[0])
        await _ouvrir_session(session, response, utilisateur)
        return await _moi(session, utilisateur)


@router.post("/deconnexion", status_code=204)
async def deconnexion(request: Request, response: Response):
    jeton = request.cookies.get(COOKIE)
    if jeton:
        async with request.app.state.sessions() as session:
            await session.execute(delete(SessionConnexion).where(SessionConnexion.empreinte == _empreinte(jeton)))
            await session.commit()
    response.delete_cookie(COOKIE, path="/")


@router.get("/moi", response_model=Moi)
async def moi(request: Request, espace=Depends(exiger_connexion)):
    if request.state.utilisateur is None:
        raise HTTPException(401, "Non connecté")
    async with request.app.state.sessions() as session:
        return await _moi(session, request.state.utilisateur)
