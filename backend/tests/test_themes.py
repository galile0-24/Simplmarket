"""Catalogue des thèmes : chargement, validation et accessibilité des avatars.

Lancement : python -m pytest tests
"""
import json
import shutil

import pytest

from app.themes import CATALOGUE, ROLES, ErreurCatalogue, charger, est_sensible, DOSSIER


def copie_du_catalogue(tmp_path):
    for fichier in DOSSIER.glob("*.json"):
        shutil.copy(fichier, tmp_path / fichier.name)
    return tmp_path


def modifier(chemin, changement):
    donnees = json.loads(chemin.read_text(encoding="utf-8"))
    changement(donnees)
    chemin.write_text(json.dumps(donnees, ensure_ascii=False), encoding="utf-8")


def test_les_trois_themes_de_depart_couvrent_les_neuf_roles():
    assert {"neutral", "football", "kitchen"} <= set(CATALOGUE)
    for theme in CATALOGUE.values():
        assert set(theme.roles) == set(ROLES), theme.id


def test_un_theme_sans_un_role_fait_echouer_le_chargement(tmp_path):
    dossier = copie_du_catalogue(tmp_path)
    modifier(dossier / "kitchen.json", lambda t: t["roles"].pop("seo"))
    with pytest.raises(ErreurCatalogue, match="(?s)kitchen.json.*seo"):
        charger(dossier)


def test_un_role_inconnu_est_refuse(tmp_path):
    dossier = copie_du_catalogue(tmp_path)
    modifier(dossier / "football.json", lambda t: t["roles"].update(stagiaire=t["roles"]["seo"]))
    with pytest.raises(ErreurCatalogue, match="stagiaire"):
        charger(dossier)


def test_l_id_doit_correspondre_au_nom_du_fichier(tmp_path):
    dossier = copie_du_catalogue(tmp_path)
    modifier(dossier / "kitchen.json", lambda t: t.update(id="cuisine"))
    with pytest.raises(ErreurCatalogue, match="nom du fichier"):
        charger(dossier)


def test_le_theme_neutre_est_obligatoire(tmp_path):
    dossier = copie_du_catalogue(tmp_path)
    (dossier / "neutral.json").unlink()
    with pytest.raises(ErreurCatalogue, match="neutral"):
        charger(dossier)


def test_secteurs_sensibles():
    assert est_sensible("Pompes funèbres Martin")
    assert est_sensible("Cabinet d'avocat en droit de la famille")
    assert not est_sensible("Boulangerie du centre")


def _luminance(hexa: str) -> float:
    canaux = [int(hexa[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lineaires = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in canaux]
    return 0.2126 * lineaires[0] + 0.7152 * lineaires[1] + 0.0722 * lineaires[2]


def contraste(a: str, b: str) -> float:
    claire, sombre = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (claire + 0.05) / (sombre + 0.05)


@pytest.mark.parametrize("theme", CATALOGUE.values(), ids=lambda t: t.id)
def test_symboles_des_avatars_lisibles_niveau_aa(theme):
    # Sur les motifs, le symbole est entouré d'un liseré de la couleur principale (voir IconeAgent) :
    # il se lit toujours sur cette couleur.
    for cle, role in theme.roles.items():
        a = role.avatar
        assert contraste(a.encre, a.couleur) >= 4.5, f"{theme.id}.{cle} : {a.encre} sur {a.couleur}"
