"""Archivage Blob et télémétrie, sans réseau : aucun appel n'est fait à Azure."""
import asyncio

import pytest

from app import stockage, telemetrie
from app.config import settings


@pytest.fixture(autouse=True)
def reglages(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test@localhost/test")
    monkeypatch.delenv("STOCKAGE_URL", raising=False)
    monkeypatch.delenv("APPLICATIONINSIGHTS_CONNECTION_STRING", raising=False)
    settings.cache_clear()
    yield
    settings.cache_clear()


class FauxAsync:
    """Contexte asynchrone qui ne fait rien : remplace l'identité Azure."""

    def __init__(self, *_, **__):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False


class FauxBlob(FauxAsync):
    """Remplace BlobServiceClient : note le dépôt demandé."""

    depots: list = []
    url = None

    def __init__(self, url, credential):
        FauxBlob.url = url

    def get_blob_client(self, conteneur, nom):
        self.cible = (conteneur, nom)
        return self

    async def upload_blob(self, donnees, **_):
        FauxBlob.depots.append((*self.cible, donnees.decode()))


def test_sans_stockage_rien_n_est_archive():
    assert asyncio.run(stockage.archiver("livrable.md", "Texte")) is False


def test_le_livrable_est_depose_dans_le_conteneur(monkeypatch):
    monkeypatch.setenv("STOCKAGE_URL", "https://compte.blob.core.windows.net")
    settings.cache_clear()
    monkeypatch.setattr(stockage, "DefaultAzureCredential", FauxAsync)
    monkeypatch.setattr(stockage, "BlobServiceClient", FauxBlob)
    FauxBlob.depots = []

    assert asyncio.run(stockage.archiver("livrable.md", "Texte")) is True
    assert FauxBlob.url == "https://compte.blob.core.windows.net"
    assert FauxBlob.depots == [("livrables", "livrable.md", "Texte")]


def test_sans_application_insights_la_telemetrie_reste_locale(monkeypatch):
    appels = []
    monkeypatch.setattr("azure.monitor.opentelemetry.configure_azure_monitor", lambda **o: appels.append(o))
    telemetrie.configurer()
    assert appels == []
    monkeypatch.setenv("APPLICATIONINSIGHTS_CONNECTION_STRING", "InstrumentationKey=00000000-0000-0000-0000-000000000000")
    telemetrie.configurer()
    assert appels == [{"logger_name": "app", "enable_live_metrics": True}]


class FauxDepot(FauxAsync):
    """Remplace BlobServiceClient pour les images : un conteneur en mémoire."""

    fichiers: dict = {}

    def __init__(self, url, credential):
        pass

    def get_blob_client(self, conteneur, nom):
        self.cible = (conteneur, nom)
        return self

    async def upload_blob(self, donnees, **_):
        FauxDepot.fichiers[self.cible] = donnees

    async def download_blob(self):
        from azure.core.exceptions import ResourceNotFoundError

        if self.cible not in FauxDepot.fichiers:
            raise ResourceNotFoundError("absent")
        contenu = FauxDepot.fichiers[self.cible]

        class Flux:
            async def readall(self):
                return contenu

        return Flux()

    async def delete_blob(self):
        from azure.core.exceptions import ResourceNotFoundError

        if FauxDepot.fichiers.pop(self.cible, None) is None:
            raise ResourceNotFoundError("absent")


def test_les_images_vont_dans_blob_storage_quand_il_est_configure(monkeypatch):
    monkeypatch.setenv("STOCKAGE_URL", "https://compte.blob.core.windows.net")
    settings.cache_clear()
    stockage.stockage.cache_clear()
    monkeypatch.setattr(stockage, "DefaultAzureCredential", FauxAsync)
    monkeypatch.setattr(stockage, "BlobServiceClient", FauxDepot)
    FauxDepot.fichiers = {}
    try:
        depot = stockage.stockage()
        assert isinstance(depot, stockage.StockageBlob)
        asyncio.run(depot.ecrire("espace/photo.jpg", b"jpeg"))
        assert FauxDepot.fichiers == {("livrables", "medias/espace/photo.jpg"): b"jpeg"}
        assert asyncio.run(depot.lire("espace/photo.jpg")) == b"jpeg"
        asyncio.run(depot.supprimer("espace/photo.jpg"))
        asyncio.run(depot.supprimer("espace/photo.jpg"))  # déjà supprimée : sans erreur
        with pytest.raises(OSError):
            asyncio.run(depot.lire("espace/photo.jpg"))
    finally:
        stockage.stockage.cache_clear()


def test_sans_blob_storage_les_images_restent_sur_le_disque():
    stockage.stockage.cache_clear()
    try:
        assert isinstance(stockage.stockage(), stockage.StockageLocal)
    finally:
        stockage.stockage.cache_clear()
