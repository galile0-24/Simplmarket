"""Identité visuelle : lecture de la page, choix de la couleur, contraste, adresses interdites."""
import asyncio
import io

import pytest
from PIL import Image

from app.identite import (
    AdresseRefusee, _Page, _luminance, _lire_couleur, _verifier, candidats, choisir_couleur, couleur_du_logo, lisible,
    preparer_logo,
)


def _png(couleur, taille=(64, 64), fond=None) -> bytes:
    image = Image.new("RGBA", taille, fond or (0, 0, 0, 0))
    image.paste(couleur, (16, 16, 48, 48))
    sortie = io.BytesIO()
    image.save(sortie, "PNG")
    return sortie.getvalue()


def _page(html: str) -> _Page:
    page = _Page()
    page.feed(html)
    return page


def test_ordre_des_logos():
    page = _page("""<link rel="icon" href="/petit.png" sizes="16x16"><link rel="apple-touch-icon" href="/carre.png">
    <link rel="icon" href="/grand.png" sizes="192x192"><link rel="icon" href="/logo.svg">
    <script type="application/ld+json">{"@graph":[{"@type":"Organization","logo":{"url":"https://a.fr/ld.png"}}]}</script>
    <footer><img src="/partenaire-logo.png"></footer><header><img class="site-logo" src="/entete.png"></header>""")
    assert candidats(page, "https://a.fr/accueil") == [
        "https://a.fr/carre.png", "https://a.fr/grand.png", "https://a.fr/ld.png", "https://a.fr/entete.png",
        "https://a.fr/partenaire-logo.png", "https://a.fr/petit.png", "https://a.fr/apple-touch-icon.png",
        "https://a.fr/favicon.ico",
    ]


def test_json_ld_invalide_ignore():
    assert candidats(_page('<script type="application/ld+json">{oops</script>'), "https://a.fr") == [
        "https://a.fr/apple-touch-icon.png", "https://a.fr/favicon.ico"]


@pytest.mark.parametrize("valeur,attendu", [("#F00", (255, 0, 0)), ("#112233", (17, 34, 51)), ("rgb(1, 2, 3)", (1, 2, 3)),
                                            ("rgb(999,0,0)", None), ("bleu", None)])
def test_lecture_des_couleurs(valeur, attendu):
    assert _lire_couleur(valeur) == attendu


@pytest.mark.parametrize("rgb", [(255, 235, 59), (255, 255, 255), (0, 200, 83), (11, 87, 208), (255, 0, 0)])
def test_couleur_toujours_lisible(rgb):
    resultat = _lire_couleur(lisible(rgb))
    assert 1.05 / (_luminance(resultat) + 0.05) >= 4.5


def test_priorite_de_la_couleur():
    rouge = _png((220, 20, 30, 255))
    assert choisir_couleur(_page('<meta name="theme-color" content="#006633">'), rouge) == "#006633"
    # Une couleur de thème blanche ne dit rien de la marque : on regarde le logo.
    du_logo = _lire_couleur(choisir_couleur(_page('<meta name="theme-color" content="#ffffff">'), rouge))
    assert du_logo[0] > 150 and du_logo[1] < 60
    assert choisir_couleur(_page("<style>:root{--bs-primary:#0d6efd}</style>"), None) is None
    assert choisir_couleur(_page("<style>:root{--brand-color:#008855}</style>"), None) is not None


def test_logo_noir_donne_une_interface_sombre():
    assert couleur_du_logo(_png((0, 0, 0, 255))) == (None, True)
    assert choisir_couleur(_page(""), _png((0, 0, 0, 255))) == "#18181b"


def test_logo_reencode_et_fichiers_refuses():
    resultat = preparer_logo(_png((200, 0, 0, 255), (800, 800)))
    with Image.open(io.BytesIO(resultat)) as image:
        assert image.format == "PNG" and image.size == (256, 256)
    assert preparer_logo(b"<svg onload=alert(1)>") is None
    assert preparer_logo(_png((1, 1, 1, 255), (8, 8))) is None


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://localhost/", "http://169.254.169.254/latest/",
                                 "http://10.0.0.1/", "http://[::1]/", "ftp://exemple.fr/", "https://a:b@1.1.1.1/",
                                 "http://1.1.1.1:6379/"])
def test_adresses_internes_refusees(url):
    with pytest.raises(AdresseRefusee):
        asyncio.run(_verifier(url))
