"""Images des clients : nettoyage du fichier, stockage, isolation et adresse publique."""
import asyncio
import io
import uuid

import pytest
from PIL import Image
from sqlalchemy import select

from app import auth, medias
from app.config import settings
from app.db import Locataire, Media, touche_locataire
from app.generation import appeler_compatible
from app.stockage import StockageLocal


def _image(format_="PNG", mode="RGBA", taille=(40, 30), **options) -> bytes:
    sortie = io.BytesIO()
    Image.new(mode, taille, (255, 0, 0, 0) if mode == "RGBA" else "red").save(sortie, format_, **options)
    return sortie.getvalue()


def test_image_reencodee_en_jpeg_sans_metadonnees():
    exif = Image.Exif()
    exif[0x010F] = "Appareil secret"
    jpeg, largeur, hauteur = medias.preparer(_image("JPEG", "RGB", exif=exif))
    with Image.open(io.BytesIO(jpeg)) as resultat:
        assert resultat.format == "JPEG" and (largeur, hauteur) == (40, 30)
        assert not resultat.getexif()


def test_transparence_sur_fond_blanc():
    jpeg, _, _ = medias.preparer(_image())
    with Image.open(io.BytesIO(jpeg)) as resultat:
        assert min(resultat.convert("RGB").getpixel((5, 5))) > 240


def test_grande_image_reduite():
    _, largeur, hauteur = medias.preparer(_image("PNG", "RGB", (3000, 1500)))
    assert (largeur, hauteur) == (2048, 1024)


@pytest.mark.parametrize("contenu", [b"<svg onload='alert(1)'></svg>", b"pas une image", _image("GIF", "P")])
def test_fichiers_refuses(contenu):
    with pytest.raises(medias.ImageRefusee):
        medias.preparer(contenu)


def test_trop_lourde():
    with pytest.raises(medias.ImageRefusee):
        medias.preparer(b"0" * (medias.TAILLE_MAX + 1))


def test_stockage_local(tmp_path):
    depot = StockageLocal(str(tmp_path))

    async def scenario():
        await depot.ecrire("espace/a.jpg", b"octets")
        assert await depot.lire("espace/a.jpg") == b"octets"
        await depot.supprimer("espace/a.jpg")
        await depot.supprimer("espace/a.jpg")
        with pytest.raises(ValueError):
            await depot.ecrire("../dehors.jpg", b"x")

    asyncio.run(scenario())
    assert not (tmp_path.parent / "dehors.jpg").exists()


def test_medias_isoles_par_client():
    assert issubclass(Media, Locataire)
    assert touche_locataire(select(Media))


def test_seule_l_adresse_a_jeton_est_publique():
    assert auth.publique("/medias/public/jeton.jpg")
    for chemin in ("/medias", "/medias/00000000-0000-0000-0000-000000000000/fichier", "/publications/historique"):
        assert not auth.publique(chemin)


def test_deepseek_previent_qu_il_ne_voit_pas_les_images(monkeypatch):
    corps = {}

    class Reponse:
        status_code = 200
        text = ""

        def json(self):
            return {"model": "m", "usage": {}, "choices": [{"message": {"content": "ok"}}]}

    class Client:
        def __init__(self, **_): ...
        async def __aenter__(self): return self
        async def __aexit__(self, *_): ...
        async def post(self, _url, headers, json):
            corps.update(json)
            return Reponse()

    monkeypatch.setattr("app.generation.httpx.AsyncClient", Client)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "x")
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    settings.cache_clear()
    try:
        asyncio.run(appeler_compatible("deepseek", "s", "demande", images=(b"i",)))
        assert isinstance(corps["messages"][1]["content"], str) and "images" in corps["messages"][1]["content"]
        asyncio.run(appeler_compatible("gemini", "s", "demande", images=(b"i",)))
        assert corps["messages"][1]["content"][0]["type"] == "image_url"
    finally:
        settings.cache_clear()


def test_aucun_detail_technique_pour_le_client():
    import re as _re

    from app.api import _erreur_reseau
    from app.reseaux import ErreurReseau

    brute = _erreur_reseau(ErreurReseau("Meta (400) : Invalid OAuth access token - fbtrace_id AbC"))
    assert brute.status_code == 502 and "fbtrace" not in brute.detail and "(400)" not in brute.detail
    lisible = "Choisissez votre Page Facebook (onglet Connexions)."
    assert _erreur_reseau(ErreurReseau(lisible)).detail == lisible
    from app import google

    assert not _re.search(r"\\.env|API_KEY|Google Cloud", google.CONSIGNE_SOURCE_ABSENTE)
