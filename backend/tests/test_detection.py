"""Détection du secteur : règles de décision, mode démo, mode réel (Claude simulé) et erreurs.

Lancement : python -m pytest tests
"""
import asyncio
import json

import httpx
import pytest

from app import detection
from app.detection import Mission, Reponse, decider, detecter, detection_demo
from app.identite import en_texte


def page(titre: str, description: str = "") -> str:
    return f'<html><head><title>{titre}</title><meta name="description" content="{description}"></head></html>'


@pytest.fixture
def site(monkeypatch):
    """Remplace le web : chaque URL renvoie la page (ou l'erreur) donnée dans `pages`."""
    pages: dict[str, object] = {}

    def repondre(requete: httpx.Request):
        contenu = pages.get(str(requete.url).rstrip("/"))
        if isinstance(contenu, Exception):
            raise contenu
        if contenu is None:
            return httpx.Response(404)
        return httpx.Response(200, text=contenu)

    original = httpx.AsyncClient
    monkeypatch.setattr(detection.httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(repondre), **kw))

    # Les sites de ces tests sont fictifs : pas de résolution DNS.
    async def adresse_publique(_url):
        return None

    monkeypatch.setattr("app.identite._verifier", adresse_publique)
    return pages


def detecter_sync(url):
    return asyncio.run(detecter(url))


@pytest.mark.parametrize(
    ("url", "titre", "description", "theme", "secteur"),
    [
        ("https://boulangerie-dupont.fr", "Boulangerie Dupont | Pains et viennoiseries", "Artisan boulanger à Lille", "kitchen", "boulangerie"),
        ("https://fc-lambersart.fr", "FC Lambersart - Club de football", "École de foot et équipes seniors", "football", "club de football"),
        ("https://traductions-martin.fr", "Martin Traduction", "Traduction anglais français pour les entreprises", "neutral", "traduction"),
        ("https://transports-leroy.fr", "Transports Leroy", "Transport de marchandises", "neutral", "transport"),
    ],
)
def test_mode_demo_choisit_le_bon_theme(site, url, titre, description, theme, secteur):
    site[url] = page(titre, description)
    resultat = detecter_sync(url)
    assert resultat.ok and resultat.mode == "demo"
    assert (resultat.theme_id, resultat.sector) == (theme, secteur)
    assert 4 <= len(resultat.suggested_missions) <= 6
    assert resultat.brand.name == titre.split(" | ")[0].split(" - ")[0]


def test_secteur_sensible_impose_le_neutre(site):
    site["https://pompes-funebres-roc.fr"] = page("Pompes funèbres Roc", "Organisation d'obsèques et restaurant")
    resultat = detecter_sync("pompes-funebres-roc.fr")
    assert resultat.theme_id == "neutral" and resultat.sensitive


def test_site_sans_activite_reconnue(site):
    site["https://exemple.fr"] = page("Bienvenue", "Notre site")
    resultat = detecter_sync("https://exemple.fr")
    assert resultat.theme_id == "neutral" and resultat.confidence < 0.6
    assert resultat.suggested_missions == detection.MISSIONS_GENERIQUES


def test_site_inaccessible(site):
    site["https://introuvable.fr"] = httpx.ConnectTimeout("délai dépassé")
    resultat = detecter_sync("https://introuvable.fr")
    assert not resultat.ok and resultat.theme_id == "neutral"
    assert resultat.message.startswith("Votre site n'a pas pu être lu")
    assert resultat.suggested_missions == detection.MISSIONS_GENERIQUES


def test_confiance_basse_neutre_avec_suggestion():
    resultat = decider(Reponse(sector="boulangerie", theme_id="kitchen", confidence=0.5, reason="site vague"), "reel")
    assert resultat.theme_id == "neutral" and resultat.suggested_theme_id == "kitchen"
    assert "Brigade" in resultat.message


def test_theme_inconnu_ramene_au_neutre():
    resultat = decider(Reponse(sector="garage", theme_id="garage", confidence=0.9, reason="?"), "reel")
    assert resultat.theme_id == "neutral" and resultat.suggested_theme_id is None


def test_secteur_sensible_meme_si_claude_l_oublie():
    resultat = decider(Reponse(sector="cabinet d'avocat", theme_id="football", confidence=0.95, reason="?"), "reel")
    assert resultat.theme_id == "neutral" and resultat.sensitive


def test_mode_reel_avec_reponse_de_claude(site, monkeypatch):
    site["https://chez-luigi.fr"] = page("Chez Luigi")
    reponse = {
        "sector": "restaurant italien", "theme_id": "kitchen", "confidence": 0.92, "sensitive": False,
        "reason": "Menu et réservations de pizzas.",
        "brand": {"name": "Chez Luigi", "target": "familles du quartier", "tone": None},
        "suggested_missions": [
            {"label": "Remplir mes tables le midi", "role_key": "ads", "brief": "Attirer les salariés du quartier."},
            {"label": "Répondre à mes avis Google", "role_key": "content", "brief": "Réponses chaleureuses."},
            {"label": "Montrer mes pizzas sur Instagram", "role_key": "social", "brief": "Deux semaines de posts."},
            {"label": "Être trouvé dans mon quartier", "role_key": "seo", "brief": "Fiche Google et site."},
        ],
    }
    demandes = []

    async def faux_claude(system, contenu, outils=(), effort=None, schema=None):
        demandes.append((system, contenu, outils))
        return "Voici mon analyse :\n" + json.dumps(reponse, ensure_ascii=False)

    monkeypatch.setattr(detection, "simule", lambda: False)
    monkeypatch.setattr(detection, "appeler_modele", faux_claude)
    resultat = detecter_sync("chez-luigi.fr")
    assert resultat.mode == "reel" and resultat.theme_id == "kitchen"
    assert resultat.brand.target == "familles du quartier" and resultat.brand.tone is None
    assert [m.label for m in resultat.suggested_missions][0] == "Remplir mes tables le midi"
    system, contenu, outils = demandes[0]
    assert outils == ("web_fetch",) and "https://chez-luigi.fr" in contenu
    assert '"id": "kitchen"' in system and "pompes funèbres" in system and "suggested_missions" in system


def test_mode_reel_reponse_inexploitable(site, monkeypatch):
    site["https://chez-luigi.fr"] = page("Chez Luigi")

    async def faux_claude(*args, **kwargs):
        return '{"theme_id": "kitchen"}'

    monkeypatch.setattr(detection, "simule", lambda: False)
    monkeypatch.setattr(detection, "appeler_modele", faux_claude)
    resultat = detecter_sync("https://chez-luigi.fr")
    assert not resultat.ok and resultat.theme_id == "neutral"
    assert "n'a pas abouti" in resultat.message


def test_mission_avec_role_inconnu_refusee():
    with pytest.raises(ValueError):
        Mission(label="Recruter", role_key="rh", brief="Trouver un apprenti.")


def test_detection_demo_directe():
    assert detection_demo("https://pizzeria-roma.fr", "Pizzeria Roma", "").theme_id == "kitchen"


def profil(**champs):
    from app.db import Marque

    valeurs = dict(nom="", site="", secteur="", description="", cible="", ton="", concurrents="",
                   theme_id="neutral", detected_sector="", theme_confirmed=False, missions_suggerees=[])
    return Marque(**{**valeurs, **champs})


def detection_cuisine(**champs):
    reponse = Reponse(sector="boulangerie", theme_id="kitchen", confidence=0.9, reason="pains",
                      brand={"name": "Dupont", "target": "habitants du quartier", "tone": "chaleureux"})
    return decider(reponse.model_copy(update=champs), "demo")


def test_appliquer_remplit_seulement_les_champs_vides():
    marque = profil(nom="Boulangerie Dupont & Fils", ton="familial")
    remplis = detection.appliquer(marque, detection_cuisine(), "https://dupont.fr")
    assert remplis == ["site", "cible", "secteur"]
    assert (marque.nom, marque.ton, marque.cible) == ("Boulangerie Dupont & Fils", "familial", "habitants du quartier")
    assert (marque.theme_id, marque.detected_sector) == ("kitchen", "boulangerie")
    # Sans missions dans la réponse, ce sont les missions génériques qui sont enregistrées.
    assert marque.missions_suggerees == [m.model_dump() for m in detection.MISSIONS_GENERIQUES]


def test_appliquer_respecte_le_theme_choisi_par_le_client():
    marque = profil(theme_id="football", theme_confirmed=True)
    detection.appliquer(marque, detection_cuisine(), "https://dupont.fr")
    assert marque.theme_id == "football" and marque.detected_sector == "boulangerie"


def test_appliquer_ne_recopie_pas_un_secteur_incertain():
    marque = profil()
    detection.appliquer(marque, detection_cuisine(confidence=0.4), "https://dupont.fr")
    assert marque.secteur == "" and marque.theme_id == "neutral"


@pytest.mark.parametrize("cible", ["http://127.0.0.1:8000/metrics", "http://redis:6379/", "http://169.254.169.254/latest/meta-data/"])
def test_analyse_refuse_le_reseau_interne(monkeypatch, cible):
    """Directement ou par une redirection : aucune requête ne doit partir vers une adresse interne."""
    demandes = []

    def repondre(requete: httpx.Request):
        demandes.append(str(requete.url))
        return httpx.Response(302, headers={"location": cible})

    original = httpx.AsyncClient
    monkeypatch.setattr(detection.httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(repondre), **kw))
    with pytest.raises(detection.SiteIllisible):
        asyncio.run(detection.lire_page(cible))
    assert demandes == []
    with pytest.raises(detection.SiteIllisible):
        asyncio.run(detection.lire_page("https://1.1.1.1/"))
    assert demandes == ["https://1.1.1.1/"]


def test_page_en_ancien_encodage_et_page_coupee():
    assert en_texte("Pâtisserie".encode("cp1252")) == "Pâtisserie"
    assert en_texte("été".encode()[:-1]) == "ét"


@pytest.mark.parametrize("a,b,attendu", [
    ("https://www.dupont.fr/", "dupont.fr", True),
    ("http://dupont.fr", "https://www.dupont.fr", True),
    ("https://dupont.fr/boutique", "https://dupont.fr", False),
    ("https://dupont.fr", "https://maconnerie-martin.fr", False),
])
def test_meme_site(a, b, attendu):
    assert detection.meme_site(a, b) is attendu


def test_remplacer_reprend_tout_le_profil_du_nouveau_site():
    marque = profil(site="https://ancien.fr", nom="Ancienne maison", description="Pains", concurrents="Martin",
                    presentation={"zone": "Lyon"}, theme_id="football", theme_confirmed=True)
    remplis = detection.remplacer(marque, detection_cuisine(), "https://nouveau.fr")
    assert (marque.site, marque.nom, marque.cible) == ("https://nouveau.fr", "Dupont", "habitants du quartier")
    assert (marque.description, marque.concurrents, marque.presentation) == ("", "", {})
    assert marque.theme_confirmed is False and marque.theme_id == detection_cuisine().theme_id
    assert "site" in remplis
