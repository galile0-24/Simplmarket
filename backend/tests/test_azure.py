"""Archivage Blob et télémétrie, sans réseau : aucun appel n'est fait à Azure."""
import asyncio

import pytest
from azure.core.exceptions import HttpResponseError, ResourceNotFoundError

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


class FauxTelechargement:
    def __init__(self, octets):
        self.octets = octets

    async def readall(self):
        return self.octets


class FauxConteneur:
    def __init__(self):
        self.blobs, self.types, self.panne = {}, {}, None

    def _verifier(self):
        if self.panne:
            raise self.panne

    async def upload_blob(self, cle, octets, overwrite, content_settings):
        self._verifier()
        assert overwrite
        self.blobs[cle], self.types[cle] = octets, content_settings.content_type

    async def download_blob(self, cle):
        self._verifier()
        if cle not in self.blobs:
            raise ResourceNotFoundError("absent")
        return FauxTelechargement(self.blobs[cle])

    async def delete_blob(self, cle):
        self._verifier()
        if cle not in self.blobs:
            raise ResourceNotFoundError("absent")
        del self.blobs[cle]


@pytest.fixture
def depot(monkeypatch):
    conteneur = FauxConteneur()
    blob = stockage.StockageBlob("https://compte.blob.core.windows.net", "medias")
    monkeypatch.setattr(blob, "_client", lambda: conteneur)
    return blob, conteneur


def test_images_dans_blob(depot):
    blob, conteneur = depot

    async def scenario():
        await blob.ecrire("espace/a.jpg", b"jpeg")
        await blob.ecrire("espace/logo-1.png", b"png")
        assert await blob.lire("espace/a.jpg") == b"jpeg"
        await blob.supprimer("espace/a.jpg")
        await blob.supprimer("espace/a.jpg")
        with pytest.raises(FileNotFoundError):
            await blob.lire("espace/a.jpg")

    asyncio.run(scenario())
    assert conteneur.types == {"espace/a.jpg": "image/jpeg", "espace/logo-1.png": "image/png"}


def test_panne_azure_traitee_comme_une_panne_de_disque(depot):
    blob, conteneur = depot
    conteneur.panne = HttpResponseError("403 interdit")

    async def scenario():
        with pytest.raises(OSError):
            await blob.ecrire("espace/a.jpg", b"jpeg")
        with pytest.raises(OSError):
            await blob.lire("espace/a.jpg")
        await blob.supprimer("espace/a.jpg")

    asyncio.run(scenario())


def test_le_choix_du_stockage_suit_la_configuration(monkeypatch):
    stockage.stockage.cache_clear()
    assert isinstance(stockage.stockage(), stockage.StockageLocal)
    monkeypatch.setenv("STOCKAGE_URL", "https://compte.blob.core.windows.net")
    settings.cache_clear()
    stockage.stockage.cache_clear()
    try:
        depot = stockage.stockage()
        assert isinstance(depot, stockage.StockageBlob) and depot.conteneur == "medias"
    finally:
        stockage.stockage.cache_clear()
