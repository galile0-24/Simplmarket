"""Où vivent les fichiers des clients. Aujourd'hui sur le disque ; demain dans un stockage cloud.

Pour passer au cloud : écrire une classe avec les mêmes trois méthodes (ecrire, lire, supprimer), l'ajouter à
`stockage()` et changer la variable STOCKAGE. Le reste de l'application ne connaît que la clé du fichier.
"""
import asyncio
import os
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from .config import settings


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
