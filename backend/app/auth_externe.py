"""Connexion avec un compte Google, Microsoft ou Apple (OpenID Connect, flux « code »).

1. /auth/externe/{fournisseur} : redirection vers le fournisseur, avec un « state » et un « nonce » aléatoires
   gardés 10 minutes dans Redis.
2. Retour : le code est échangé contre un jeton d'identité, directement auprès du fournisseur (HTTPS, avec le
   secret de l'application). Comme le jeton ne transite pas par le navigateur, sa signature n'a pas besoin
   d'être revérifiée (OpenID Connect Core, 3.1.3.7) ; l'émetteur, le destinataire, l'expiration et le nonce
   le sont.
3. Le compte externe déjà relié ouvre la session. Sinon, une adresse e-mail déjà inscrite n'est reliée que si
   le fournisseur garantit qu'elle est vérifiée (Microsoft ne le garantit pas : l'adresse d'un compte Microsoft
   peut être saisie librement, on ne la relie donc jamais d'office). Sinon, un nouveau compte est créé.
"""
import base64
import json
import secrets
import time
from dataclasses import dataclass
from urllib.parse import parse_qs, urlencode

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select

from .auth import _ouvrir_session, hacher
from .config import settings
from .db import ESPACE_HISTORIQUE, Espace, IdentiteExterne, Utilisateur, objectifs_de_depart

router = APIRouter(prefix="/auth/externe")
DUREE_ETAT = 600


@dataclass(frozen=True)
class Fournisseur:
    cle: str
    nom: str
    autorisation: str
    jeton: str
    emetteurs: tuple[str, ...]
    portees: str
    # Le fournisseur garantit-il que l'adresse e-mail appartient à la personne ?
    email_fiable: bool


FOURNISSEURS = {
    "google": Fournisseur("google", "Google", "https://accounts.google.com/o/oauth2/v2/auth",
                          "https://oauth2.googleapis.com/token",
                          ("https://accounts.google.com", "accounts.google.com"), "openid email profile", True),
    "microsoft": Fournisseur("microsoft", "Microsoft", "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
                             "https://login.microsoftonline.com/common/oauth2/v2.0/token",
                             # Multi-locataires : l'émetteur contient l'identifiant du locataire du compte.
                             ("https://login.microsoftonline.com/",), "openid email profile", False),
    "apple": Fournisseur("apple", "Apple", "https://appleid.apple.com/auth/authorize",
                         "https://appleid.apple.com/auth/token", ("https://appleid.apple.com",), "name email", True),
}


class ErreurExterne(Exception):
    pass


def identifiants(cle: str) -> tuple[str, str] | None:
    """(client_id, secret) du fournisseur, ou None s'il n'est pas configuré."""
    r = settings()
    if cle == "google":
        return (r.google_client_id, r.google_client_secret) if r.connexion_google and r.google_client_id else None
    if cle == "microsoft":
        return (r.microsoft_client_id, r.microsoft_client_secret) if r.microsoft_client_id else None
    if cle == "apple":
        if not (r.apple_client_id and r.apple_team_id and r.apple_key_id and r.apple_private_key):
            return None
        return r.apple_client_id, secret_apple()
    return None


def disponibles() -> list[str]:
    return [cle for cle in FOURNISSEURS if identifiants(cle)]


def _b64(octets: bytes) -> str:
    return base64.urlsafe_b64encode(octets).rstrip(b"=").decode()


def secret_apple() -> str:
    """Apple n'a pas de secret fixe : c'est un jeton ES256 signé avec la clé « Sign in with Apple » (.p8)."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

    r = settings()
    maintenant = int(time.time())
    entete = _b64(json.dumps({"alg": "ES256", "kid": r.apple_key_id}).encode())
    charge = _b64(json.dumps({"iss": r.apple_team_id, "iat": maintenant, "exp": maintenant + 3600,
                              "aud": "https://appleid.apple.com", "sub": r.apple_client_id}).encode())
    cle = serialization.load_pem_private_key(r.apple_private_key.replace("\\n", "\n").encode(), password=None)
    der = cle.sign(f"{entete}.{charge}".encode(), ec.ECDSA(hashes.SHA256()))
    x, y = decode_dss_signature(der)
    return f"{entete}.{charge}.{_b64(x.to_bytes(32, 'big') + y.to_bytes(32, 'big'))}"


def redirection(cle: str) -> str:
    return f"{settings().url_interface.rstrip('/')}/api/auth/externe/{cle}/retour"


def url_autorisation(cle: str, etat: str, nonce: str) -> str:
    f = FOURNISSEURS[cle]
    client_id, _ = identifiants(cle)
    parametres = {"client_id": client_id, "redirect_uri": redirection(cle), "response_type": "code",
                  "scope": f.portees, "state": etat, "nonce": nonce}
    if cle == "google":
        parametres["prompt"] = "select_account"
    if cle == "microsoft":
        parametres["prompt"] = "select_account"
    if cle == "apple":
        # Apple renvoie le code par un formulaire (POST) dès qu'on demande le nom ou l'e-mail.
        parametres["response_mode"] = "form_post"
    return f"{f.autorisation}?{urlencode(parametres)}"


def lire_jeton(jeton: str) -> dict:
    """Contenu d'un jeton JWT (sans vérifier la signature : voir l'en-tête du module)."""
    try:
        charge = jeton.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(charge + "=" * (-len(charge) % 4)))
    except (IndexError, ValueError) as e:
        raise ErreurExterne("Jeton d'identité illisible") from e


def verifier_jeton(cle: str, revendications: dict, nonce: str) -> dict:
    f = FOURNISSEURS[cle]
    client_id, _ = identifiants(cle)
    emetteur = revendications.get("iss", "")
    if not (emetteur in f.emetteurs or (cle == "microsoft" and emetteur.startswith(f.emetteurs[0]))):
        raise ErreurExterne("Émetteur inattendu")
    audience = revendications.get("aud")
    if client_id not in (audience if isinstance(audience, list) else [audience]):
        raise ErreurExterne("Jeton destiné à une autre application")
    if int(revendications.get("exp", 0)) < time.time() - 60:
        raise ErreurExterne("Jeton expiré")
    if revendications.get("nonce") != nonce:
        raise ErreurExterne("Nonce invalide")
    if not revendications.get("sub"):
        raise ErreurExterne("Identifiant du compte absent")
    email = (revendications.get("email") or revendications.get("preferred_username") or "").strip().lower()
    verifie = revendications.get("email_verified") in (True, "true")
    return {"sujet": str(revendications["sub"]), "email": email,
            "email_verifie": f.email_fiable and verifie and "@" in email,
            "nom": revendications.get("name") or ""}


async def echanger(cle: str, code: str) -> dict:
    f = FOURNISSEURS[cle]
    client_id, secret = identifiants(cle)
    try:
        async with httpx.AsyncClient(timeout=20) as http:
            reponse = await http.post(f.jeton, data={
                "grant_type": "authorization_code", "code": code, "redirect_uri": redirection(cle),
                "client_id": client_id, "client_secret": secret,
            }, headers={"Accept": "application/json"})
    except httpx.HTTPError as e:
        raise ErreurExterne(f"{f.nom} injoignable") from e
    if reponse.status_code >= 400 or "id_token" not in reponse.text:
        raise ErreurExterne(f"{f.nom} a refusé le code ({reponse.status_code})")
    return lire_jeton(reponse.json()["id_token"])


async def relier(session, cle: str, identite: dict) -> Utilisateur:
    """L'utilisateur du compte externe : déjà relié, relié par e-mail vérifié, ou nouveau."""
    lien = await session.get(IdentiteExterne, {"fournisseur": cle, "sujet": identite["sujet"]})
    if lien:
        utilisateur = await session.get(Utilisateur, lien.utilisateur_id)
        if utilisateur:
            return utilisateur
    email = identite["email"]
    if not email or "@" not in email:
        raise ErreurExterne("adresse")
    existant = await session.scalar(select(Utilisateur).where(Utilisateur.email == email))
    if existant:
        if not identite["email_verifie"]:
            # Sans garantie du fournisseur, quelqu'un pourrait se faire passer pour le titulaire de l'adresse.
            raise ErreurExterne("existant")
        utilisateur = existant
    else:
        premier = not await session.scalar(select(func.count()).select_from(Utilisateur))
        historique = premier and await session.get(Espace, ESPACE_HISTORIQUE)
        if historique:
            espace = historique
        else:
            espace = Espace(nom=identite["nom"] or email.split("@")[1].split(".")[0].capitalize())
            session.add(espace)
            await session.flush()
            session.add_all(objectifs_de_depart(espace.id))
        # Mot de passe aléatoire jamais communiqué : ce compte se connecte par le fournisseur.
        utilisateur = Utilisateur(email=email, mot_de_passe=hacher(secrets.token_urlsafe(32)), espace_id=espace.id)
        session.add(utilisateur)
        await session.flush()
    session.add(IdentiteExterne(fournisseur=cle, sujet=identite["sujet"], utilisateur_id=utilisateur.id, email=email))
    await session.flush()
    return utilisateur


def _interface(etat: str) -> RedirectResponse:
    return RedirectResponse(f"{settings().url_interface}/?connexion={etat}", status_code=303)


@router.get("/{cle}")
async def commencer(cle: str, request: Request):
    if cle not in FOURNISSEURS or not identifiants(cle):
        return _interface("indisponible")
    etat, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    await request.app.state.file.set(f"externe:{etat}", f"{cle}|{nonce}", ex=DUREE_ETAT)
    return RedirectResponse(url_autorisation(cle, etat, nonce))


async def _terminer(cle: str, request: Request, state: str, code: str, error: str) -> RedirectResponse:
    attendu = await request.app.state.file.getdel(f"externe:{state}") if state else None
    attendu = (attendu.decode() if isinstance(attendu, bytes) else attendu) or ""
    cle_attendue, _, nonce = attendu.partition("|")
    if error or not code or cle_attendue != cle:
        return _interface("annulee")
    try:
        identite = verifier_jeton(cle, await echanger(cle, code), nonce)
    except ErreurExterne:
        return _interface("erreur")
    reponse = _interface("ok")
    async with request.app.state.sessions() as session:
        try:
            utilisateur = await relier(session, cle, identite)
        except ErreurExterne as e:
            return _interface(str(e) if str(e) in ("existant", "adresse") else "erreur")
        await _ouvrir_session(session, reponse, utilisateur)
    return reponse


@router.get("/{cle}/retour")
async def retour(cle: str, request: Request, state: str = "", code: str = "", error: str = ""):
    return await _terminer(cle, request, state, code, error)


@router.post("/{cle}/retour")
async def retour_formulaire(cle: str, request: Request):
    """Apple renvoie le code par un formulaire (response_mode=form_post, encodé comme une URL)."""
    champs = parse_qs((await request.body()).decode(errors="replace"))
    lire = lambda nom: (champs.get(nom) or [""])[0]
    return await _terminer(cle, request, lire("state"), lire("code"), lire("error"))
