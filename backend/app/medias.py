"""Images envoyées par les clients : vérifiées, réencodées, rangées par client.

- Chaque image est réencodée en JPEG : Instagram l'exige, un fichier piégé ne survit pas, et les métadonnées
  (position GPS d'une photo de téléphone, par exemple) sont retirées.
- Une image est privée. Elle n'a une adresse publique que le temps que les réseaux viennent la chercher.
"""
import asyncio
import io
import logging
import secrets
import threading
import uuid
from datetime import datetime, timedelta, timezone

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import delete, func, select

from .config import settings
from .db import Media, Publication, espace_de
from .reseaux import ErreurReseau
from .stockage import stockage

log = logging.getLogger(__name__)

TAILLE_MAX = 10 * 1024 * 1024
COTE_MAX = 2048
PIXELS_MAX = 40_000_000
MAX_PAR_DEMANDE = 4
# Les réseaux viennent chercher l'image à l'heure de publication : on leur laisse une marge.
MARGE_PARTAGE = timedelta(days=1)
PREFIXE = "media:"


# Décoder une très grande photo prend beaucoup de mémoire : une seule à la fois par processus.
_DECODAGE = threading.BoundedSemaphore(1)


class ImageRefusee(Exception):
    """Message lisible par le client."""


def preparer(octets: bytes) -> tuple[bytes, int, int]:
    """Renvoie (JPEG sans métadonnées, largeur, hauteur)."""
    if len(octets) > TAILLE_MAX:
        raise ImageRefusee("Image trop lourde : 10 Mo au maximum.")
    try:
        with _DECODAGE, Image.open(io.BytesIO(octets), formats=("JPEG", "PNG", "WEBP")) as source:
            if source.width * source.height > PIXELS_MAX:
                raise ImageRefusee("Image trop grande : 40 millions de pixels au maximum.")
            image = ImageOps.exif_transpose(source)
            if image.mode in ("RGBA", "LA") or "transparency" in image.info:
                image = image.convert("RGBA")
                fond = Image.new("RGB", image.size, "white")
                fond.paste(image, mask=image.getchannel("A"))
                image = fond
            image = image.convert("RGB")
            image.thumbnail((COTE_MAX, COTE_MAX), Image.Resampling.LANCZOS)
            sortie = io.BytesIO()
            image.save(sortie, "JPEG", quality=88, optimize=True)
            return sortie.getvalue(), image.width, image.height
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError) as e:
        raise ImageRefusee("Format non pris en charge : envoyez une image JPEG, PNG ou WebP.") from e


async def enregistrer(session, octets: bytes, nom: str) -> Media:
    espace = espace_de(session)
    jpeg, largeur, hauteur = await asyncio.to_thread(preparer, octets)
    utilise = await session.scalar(select(func.coalesce(func.sum(Media.taille), 0)))
    if utilise + len(jpeg) > settings().medias_quota_mo * 1024 * 1024:
        raise ImageRefusee("Espace de stockage plein : supprimez d'anciennes conversations pour en libérer.")
    identifiant = uuid.uuid4()
    cle = f"{espace}/{identifiant}.jpg"
    await stockage().ecrire(cle, jpeg)
    media = Media(id=identifiant, nom=(nom or "image")[:200], taille=len(jpeg), largeur=largeur, hauteur=hauteur,
                  cle=cle, jeton=secrets.token_urlsafe(32))
    session.add(media)
    try:
        await session.commit()
    except Exception:
        await stockage().supprimer(cle)
        raise
    return media


async def supprimer(session, medias: list[Media]) -> None:
    """Retire les lignes puis les fichiers : un fichier orphelin est sans danger, une ligne sans fichier non."""
    if not medias:
        return
    cles = [m.cle for m in medias]
    await session.execute(delete(Media).where(Media.id.in_([m.id for m in medias])))
    await session.commit()
    for cle in cles:
        await stockage().supprimer(cle)


async def supprimer_des_jobs(session, jobs: list[uuid.UUID]) -> None:
    """Images d'une conversation supprimée, sauf celles encore montrées dans l'historique des publications."""
    if not jobs:
        return
    medias = (await session.scalars(select(Media).where(Media.job_id.in_(jobs)))).all()
    if not medias:
        return
    gardees = set((await session.scalars(
        select(Publication.image_url).where(Publication.image_url.in_([f"{PREFIXE}{m.id}" for m in medias]))
    )).all())
    await supprimer(session, [m for m in medias if f"{PREFIXE}{m.id}" not in gardees])


async def images_du_job(session, job_id: uuid.UUID) -> tuple[bytes, ...]:
    """Les images jointes à une mission, pour que l'expert les voie."""
    medias = (await session.scalars(select(Media).where(Media.job_id == job_id).order_by(Media.cree_le))).all()
    images = []
    for m in medias:
        try:
            images.append(await stockage().lire(m.cle))
        except OSError:
            log.warning("Image %s introuvable dans le stockage", m.id)
    return tuple(images)


def partager(media: Media, jusqu_au: datetime) -> None:
    fin = jusqu_au + MARGE_PARTAGE
    if media.partage_jusquau is None or media.partage_jusquau < fin:
        media.partage_jusquau = fin


def peut_partager() -> bool:
    return bool(settings().url_publique)


async def adresse(session, image_url: str) -> str | None:
    """L'adresse que le réseau doit lire, calculée au moment de publier (l'adresse du serveur peut avoir changé)."""
    if not image_url:
        return None
    if not image_url.startswith(PREFIXE):
        return image_url
    media = await session.get(Media, uuid.UUID(image_url.removeprefix(PREFIXE)))
    if media is None:
        raise ErreurReseau("L'image de cette publication n'existe plus.")
    if not peut_partager():
        raise ErreurReseau("Les réseaux ne peuvent pas lire une image sur votre ordinateur : renseignez URL_PUBLIQUE.")
    return f"{settings().url_publique.rstrip('/')}/api/medias/public/{media.jeton}.jpg"
