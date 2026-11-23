"""Fichiers de l'application : images et logos des clients, archives des livrables approuvés.

Images et logos : dans Blob Storage dès que STOCKAGE_URL est renseigné (partagés entre tous les pods), sinon sur le
disque (poste de développement). Le reste de l'application ne connaît que la clé du fichier.

Archives : toujours dans Blob Storage. L'accès passe par l'identité managée du pod (Workload Identity), sans clé
ni chaîne de connexion.
"""
import asyncio
import logging
import os
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from azure.core.exceptions import AzureError, ResourceNotFoundError
from azure.identity.aio import DefaultAzureCredential
from azure.storage.blob import ContentSettings
from azure.storage.blob.aio import BlobServiceClient

from .config import settings

log = logging.getLogger(__name__)


class Stockage(Protocol):
    async def ecrire(self, cle: str, octets: bytes) -> None: ...
    async def lire(self, cle: str) -> bytes: ...
    async def supprimer(self, cle: str) -> None: ...


class StockageLocal:
    def __init__(self, racine: str) -> None:
        self.racine = Path(racine).resolve()

    def _chemin(self, cle: str) -> Path:
        chemin = (self.racine / cle).resolve()
        if not chemin.is_relative_to(self.racine):
            raise ValueError("Clé de fichier invalide")
        return chemin

    def _ecrire(self, cle: str, octets: bytes) -> None:
        chemin = self._chemin(cle)
        chemin.parent.mkdir(parents=True, exist_ok=True)
        # Écriture puis renommage : un fichier à moitié écrit n'est jamais lu.
        provisoire = chemin.with_name(f".{uuid.uuid4().hex}.tmp")
        try:
            provisoire.write_bytes(octets)
            os.replace(provisoire, chemin)
        finally:
            provisoire.unlink(missing_ok=True)

    async def ecrire(self, cle: str, octets: bytes) -> None:
        await asyncio.to_thread(self._ecrire, cle, octets)

    async def lire(self, cle: str) -> bytes:
        return await asyncio.to_thread(self._chemin(cle).read_bytes)

    async def supprimer(self, cle: str) -> None:
        await asyncio.to_thread(self._chemin(cle).unlink, True)


class StockageBlob:
    """Une erreur d'Azure devient une OSError, comme une erreur de disque : l'application les traite pareil."""

    def __init__(self, url: str, conteneur: str) -> None:
        self.url, self.conteneur = url, conteneur
        self._boucle = None
        self._identite = None
        self._service = None

    def _client(self):
        # Le jeton d'accès est gardé d'un appel à l'autre. Un client asynchrone appartient à une boucle.
        boucle = asyncio.get_running_loop()
        if self._boucle is not boucle:
            self._identite = DefaultAzureCredential()
            self._service = BlobServiceClient(self.url, credential=self._identite)
            self._boucle = boucle
        return self._service.get_container_client(self.conteneur)

    async def ecrire(self, cle: str, octets: bytes) -> None:
        type_contenu = "image/png" if cle.endswith(".png") else "image/jpeg"
        try:
            await self._client().upload_blob(
                cle, octets, overwrite=True, content_settings=ContentSettings(content_type=type_contenu)
            )
        except AzureError as e:
            log.warning("Écriture de %s dans Blob impossible : %s", cle, e)
            raise OSError("Stockage indisponible") from e

    async def lire(self, cle: str) -> bytes:
        try:
            return await (await self._client().download_blob(cle)).readall()
        except ResourceNotFoundError as e:
            raise FileNotFoundError(cle) from e
        except AzureError as e:
            log.warning("Lecture de %s dans Blob impossible : %s", cle, e)
            raise OSError("Stockage indisponible") from e

    async def supprimer(self, cle: str) -> None:
        """Un fichier resté en place est sans danger : l'échec est journalisé, sans bloquer le client."""
        try:
            await self._client().delete_blob(cle)
        except ResourceNotFoundError:
            pass
        except AzureError as e:
            log.warning("Suppression de %s dans Blob impossible : %s", cle, e)

    async def fermer(self) -> None:
        if self._service:
            await self._service.close()
            await self._identite.close()
        self._boucle = self._service = self._identite = None


@lru_cache
def stockage() -> Stockage:
    reglages = settings()
    if reglages.stockage_url:
        return StockageBlob(reglages.stockage_url, reglages.conteneur_medias)
    return StockageLocal(reglages.dossier_medias)


async def fermer_stockage() -> None:
    depot = stockage()
    if isinstance(depot, StockageBlob):
        await depot.fermer()


async def archiver(nom: str, contenu: str) -> bool:
    """Dépose le livrable dans le conteneur. Renvoie False si l'archivage n'est pas configuré."""
    reglages = settings()
    if not reglages.stockage_url:
        return False
    async with (
        DefaultAzureCredential() as identite,
        BlobServiceClient(reglages.stockage_url, credential=identite) as client,
    ):
        await client.get_blob_client(reglages.conteneur_livrables, nom).upload_blob(
            contenu.encode(),
            overwrite=True,
            content_settings=ContentSettings(content_type="text/markdown; charset=utf-8"),
        )
    return True
