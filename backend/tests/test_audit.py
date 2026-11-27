"""Audit public : le conseil respecte les données du client et propose le bon crédit.

Lancement : python -m pytest tests
"""
from types import SimpleNamespace

import pytest

from app import audit, credits, generation


@pytest.fixture(autouse=True)
def reglages(monkeypatch):
    r = SimpleNamespace(modele="claude-opus-5-5", modele_deepseek="deepseek-chat", modele_gemini="gemini-flash-latest",
                        modele_openai="gpt-5-mini", taux_usd_eur=0.92, marge_credits=0.30, packs_credits="10,25,50,100")
    for module in (audit, credits, generation):
        monkeypatch.setattr(module, "settings", lambda: r)


def test_les_plus_protecteurs_en_premier():
    liste = audit.fournisseurs()
    assert liste[0].cle == "openai" and liste[-1].cle == "deepseek"
    assert all(f.cout_mission_eur > 0 for f in liste)


def test_deepseek_jamais_conseille_avec_des_donnees_personnelles():
    for priorite in ("qualite", "cout", "souverainete"):
        conseil = audit.conseiller(audit.DemandeAudit(donnees="clients", priorite=priorite))
        assert conseil.principal.cle != "deepseek" and (conseil.secours is None or conseil.secours.cle != "deepseek")


def test_contenus_publics_et_cout_peuvent_retenir_le_moins_cher():
    conseil = audit.conseiller(audit.DemandeAudit(donnees="aucune", priorite="cout"))
    assert conseil.principal.cle == "deepseek"


def test_activite_sensible_detectee_dans_le_texte():
    conseil = audit.conseiller(audit.DemandeAudit(activite="Cabinet d'avocats", donnees="clients", priorite="qualite"))
    assert conseil.donnees == "sensibles" and conseil.principal.rgpd == "fort"
    assert any("anonymis" in v for v in conseil.vigilance)


def test_qualite_retient_claude():
    conseil = audit.conseiller(audit.DemandeAudit(donnees="clients", priorite="qualite"))
    assert conseil.principal.cle == "claude"


def test_pack_ou_facturation_mensuelle():
    petit = audit.conseiller(audit.DemandeAudit(missions_par_mois=10, priorite="qualite"))
    assert petit.pack_eur is not None and petit.pack_eur >= petit.budget_mensuel_eur
    gros = audit.conseiller(audit.DemandeAudit(missions_par_mois=2000, priorite="qualite"))
    assert gros.pack_eur is None and "mensuelle" in gros.formule
