"""Aperçu des publications : découpage des livrables en posts, annonces, e-mails et articles.

Lancement : python -m pytest tests
"""
import asyncio
import json

from app import apercu
from app.apercu import lire_markdown, preparer
from app.generation import _simuler_agent

NOTE_RELECTURE = "\n\n---\n*Relu et validé par l'agent Relecture.*"
CONTEXTE = "Marque : Boulangerie Dupont"


def test_livrable_reseaux_sociaux_de_la_demo():
    livrable = _simuler_agent("social", "Prépare un post", CONTEXTE) + NOTE_RELECTURE
    (post,) = lire_markdown("social", "Prépare un post", livrable).publications
    assert (post.type, post.plateforme) == ("social", "linkedin")
    assert post.texte.startswith("Chez Boulangerie Dupont") and "#" not in post.texte
    assert post.hashtags == ["marketing", "PME", "productivité"]


def test_plusieurs_reseaux_et_idee_de_visuel():
    livrable = (
        "# Lancement\n\n## Post Instagram\nNotre nouvelle baguette est arrivée 🥖\n\n**Visuel** : la baguette sur le comptoir\n\n"
        "#boulangerie #artisan\n\n## Tweet\nLa baguette du siècle est là.\n\n## Calendrier\n| Jour | Sujet |\n|---|---|\n| Lundi | Pain |"
    )
    posts = lire_markdown("social", "Annonce", livrable).publications
    assert [(p.plateforme, p.texte) for p in posts] == [
        ("instagram", "Notre nouvelle baguette est arrivée 🥖"),
        ("x", "La baguette du siècle est là."),
    ]
    assert posts[0].visuel == "la baguette sur le comptoir" and posts[0].hashtags == ["boulangerie", "artisan"]


def test_annonces_google_de_la_demo():
    livrable = _simuler_agent("ads", "Campagne", CONTEXTE) + NOTE_RELECTURE
    (annonce,) = lire_markdown("ads", "Campagne", livrable).publications
    assert annonce.type == "annonce"
    # Le titre de démo dépasse les 30 caractères de Google : l'aperçu le signalera au client.
    assert annonce.titres == ["Boulangerie Dupont : essai gratuit", "Gagnez 2 h par semaine"]
    assert all(d.endswith(".") for d in annonce.descriptions) and len(annonce.descriptions) == 2


def test_article_ou_lettre_d_information():
    livrable = _simuler_agent("contenu", "Rédige un article sur le pain", CONTEXTE) + NOTE_RELECTURE
    (article,) = lire_markdown("contenu", "Rédige un article sur le pain", livrable).publications
    assert article.type == "article" and article.titre == "Rédige un article sur le pain"
    assert "Relu et validé" not in article.texte and article.texte.startswith("**Accroche**")
    (email,) = lire_markdown("contenu", "Écris la newsletter de novembre", livrable).publications
    assert email.type == "email"


def test_agents_sans_publication():
    assert asyncio.run(preparer("seo", "Audit", "# Audit")).publications == []


def test_mode_reel_utilise_claude_puis_se_replie(monkeypatch):
    monkeypatch.setattr(apercu, "simule", lambda: False)
    reponse = {"publications": [{"type": "social", "plateforme": "facebook", "titre": None, "texte": "Bonjour !",
                                 "hashtags": [], "visuel": None, "titres": [], "descriptions": []}]}

    async def bon(*args, **kwargs):
        return json.dumps(reponse)

    monkeypatch.setattr(apercu, "appeler_modele", bon)
    assert asyncio.run(preparer("social", "Post", "## Post Facebook\nBonjour !")).publications[0].plateforme == "facebook"

    async def mauvais(*args, **kwargs):
        return "pas du JSON"

    monkeypatch.setattr(apercu, "appeler_modele", mauvais)
    (post,) = asyncio.run(preparer("social", "Post", "## Post LinkedIn\nBonjour")).publications
    assert post.plateforme == "linkedin"


def test_modification_de_page_facebook_dans_l_apercu():
    from app.apercu import SCHEMA, Apercu
    item = SCHEMA["properties"]["publications"]["items"]
    assert "page_facebook" in item["properties"]["type"]["enum"] and "fiche" in item["required"]
    apercu = Apercu.model_validate({"publications": [{
        "type": "page_facebook", "texte": "", "fiche": {"a_propos": "Pain au levain depuis 1987", "telephone": None}}]})
    assert apercu.publications[0].fiche.a_propos.startswith("Pain") and apercu.publications[0].appliquee_le is None
