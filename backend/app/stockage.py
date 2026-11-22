"""Archives des livrables approuvés dans Blob Storage.

L'accès se fait avec l'identité managée du pod (Workload Identity) : aucune clé ni chaîne de connexion.
"""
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
