"""Fichiers de l'application.

- Archives des livrables approuvés dans Blob Storage : l'accès se fait avec l'identité managée du pod
  (Workload Identity), sans clé ni chaîne de connexion.
- Images envoyées par les clients : sur le disque (DOSSIER_MEDIAS) ; le reste de l'application ne connaît que
  la clé du fichier.
"""
import asyncio
import os
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from azure.identity.aio import DefaultAzureCredential
from azure.storage.blob import ContentSettings
from azure.storage.blob.aio import BlobServiceClient

from .config import settings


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


@lru_cache
def stockage() -> Stockage:
    return StockageLocal(settings().dossier_medias)
