"""Profil de l'entreprise : la présentation facultative arrive dans le contexte des agents.

Lancement : python -m pytest tests
"""
from app.api import MarqueEntree
from app.db import Marque


def test_presentation_filtree_et_lue_par_les_agents():
    entree = MarqueEntree(nom="Boulangerie Dupont", presentation={
        "histoire": "  Fondée en 1998  ", "a_eviter": "Pas de tutoiement", "inconnue": "ignorée", "zone": "   ",
    })
    assert entree.presentation == {"histoire": "Fondée en 1998", "a_eviter": "Pas de tutoiement"}
    texte = Marque(**entree.model_dump()).en_texte()
    assert "Histoire et valeurs : Fondée en 1998" in texte
    assert "À éviter dans les contenus : Pas de tutoiement" in texte
    assert "ignorée" not in texte and "Zone" not in texte


def test_profil_sans_presentation():
    assert Marque(nom="X", presentation=None).en_texte() == "Marque : X"
