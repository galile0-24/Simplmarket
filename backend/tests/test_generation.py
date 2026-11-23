"""Tests sans réseau : aucun appel n'est fait à Gemini, à PostgreSQL ou à Redis."""
import asyncio
from types import SimpleNamespace

import pytest
from google.genai import errors as genai_errors

from app import generation
from app.config import settings
from app.consommation import collecte as generation_collecte


@pytest.fixture(autouse=True)
def reglages(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test@localhost/test")
    monkeypatch.setenv("DUREE_ETAPE_SIMULEE", "0")
    monkeypatch.setenv("GENERATEUR", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "cle-de-test")
    monkeypatch.setenv("RECHERCHE_WEB", "false")
    settings.cache_clear()
    yield
    settings.cache_clear()


class FauxClient:
    """Remplace genai.Client : note l'appel reçu et renvoie la réponse (ou l'erreur) prévue."""

    dernier_appel: dict = {}
    reponse = None

    def __init__(self, **_):
        self.aio = self

    async def __aenter__(self):
        return SimpleNamespace(models=self)

    async def __aexit__(self, *_):
        return False

    async def generate_content(self, **appel):
        FauxClient.dernier_appel = appel
        if isinstance(FauxClient.reponse, Exception):
            raise FauxClient.reponse
        return FauxClient.reponse


def reponse_gemini(texte="Livrable", morceaux=(), pages=()):
    candidat = SimpleNamespace(
        finish_reason=SimpleNamespace(name="STOP"),
        grounding_metadata=SimpleNamespace(grounding_chunks=list(morceaux)),
        url_context_metadata=SimpleNamespace(url_metadata=list(pages)),
    )
    return SimpleNamespace(candidates=[candidat], text=texte)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(generation.genai, "Client", FauxClient)
    FauxClient.reponse = reponse_gemini()
    return FauxClient


def appeler(**options):
    return asyncio.run(generation.appeler_gemini(system="Consigne", contenu=options.pop("contenu", "Demande"), **options))


def test_sans_recherche_web_retire_google_et_interdit_d_inventer(client):
    appeler(outils=("web_search",))
    config = client.dernier_appel["config"]
    assert config.tools is None
    assert "N'invente aucune source" in config.system_instruction


def test_avec_recherche_web_google_reste_actif(client, monkeypatch):
    monkeypatch.setenv("RECHERCHE_WEB", "true")
    settings.cache_clear()
    appeler(outils=("web_search",))
    config = client.dernier_appel["config"]
    assert config.tools[0].google_search is not None
    assert "N'invente" not in config.system_instruction


def test_une_url_de_la_demande_doit_etre_lue(client):
    appeler(outils=("web_search", "web_fetch"), contenu="Audit de https://exemple.fr/page.")
    assert "lis ces pages avec ton outil de lecture d'URL : https://exemple.fr/page." in client.dernier_appel["contents"]
    assert client.dernier_appel["config"].tools[0].url_context is not None


def test_sans_outil_de_lecture_la_demande_reste_intacte(client):
    appeler(contenu="Commente https://exemple.fr")
    assert client.dernier_appel["contents"] == "Commente https://exemple.fr"


def test_les_modeles_2x_n_ont_pas_de_niveau_de_reflexion(client, monkeypatch):
    monkeypatch.setenv("MODELE_GEMINI", "gemini-2.5-flash")
    settings.cache_clear()
    appeler()
    assert client.dernier_appel["config"].thinking_config is None


def test_les_sources_viennent_des_pages_reellement_recuperees(client):
    succes = generation.genai_types.UrlRetrievalStatus.URL_RETRIEVAL_STATUS_SUCCESS
    echec = generation.genai_types.UrlRetrievalStatus.URL_RETRIEVAL_STATUS_ERROR
    client.reponse = reponse_gemini(
        pages=[
            SimpleNamespace(retrieved_url="https://lue.fr", url_retrieval_status=succes),
            SimpleNamespace(retrieved_url="https://perdue.fr", url_retrieval_status=echec),
        ]
    )
    texte = appeler(outils=("web_fetch",))
    assert "## Sources" in texte
    assert "[https://lue.fr](https://lue.fr)" in texte
    assert "https://perdue.fr (page non lue)" in texte


def test_pas_de_section_sources_sans_page(client):
    assert "## Sources" not in appeler()


@pytest.mark.parametrize("code", [408, 429])
def test_limite_de_debit_retentee(client, code):
    client.reponse = genai_errors.ClientError(code, {"error": {"message": "quota", "status": "X"}})
    with pytest.raises(generation.ErreurTemporaire):
        appeler()


def test_panne_de_google_retentee(client):
    client.reponse = genai_errors.ServerError(503, {"error": {"message": "surcharge", "status": "X"}})
    with pytest.raises(generation.ErreurTemporaire):
        appeler()


def test_erreur_definitive_sans_detail_interne(client):
    client.reponse = genai_errors.ClientError(400, {"error": {"message": "projet 12345 interdit", "status": "X"}})
    with pytest.raises(generation.ErreurDefinitive) as erreur:
        appeler()
    assert "12345" not in str(erreur.value)


def test_reponse_vide_bloquee_est_un_refus(client):
    client.reponse = SimpleNamespace(candidates=[], text=None)
    with pytest.raises(generation.ErreurDefinitive):
        appeler()


def relire_avec(monkeypatch, brouillon, relecture):
    async def faux_modele(**_):
        return relecture

    monkeypatch.setattr(generation, "appeler_modele", faux_modele)
    return asyncio.run(generation.relire("veille", "Demande", "", brouillon))[0]


def test_la_relecture_ne_peut_pas_retirer_l_avertissement(monkeypatch):
    assert relire_avec(monkeypatch, "Brouillon", "Final").startswith(generation.AVIS_SANS_RECHERCHE)


def test_la_relecture_ne_peut_pas_retirer_les_sources(monkeypatch):
    texte = relire_avec(monkeypatch, f"Brouillon{generation.TITRE_SOURCES}- [a](https://a.fr)", "Final")
    assert texte.endswith(f"Final{generation.TITRE_SOURCES}- [a](https://a.fr)")


def test_pas_d_avertissement_quand_la_recherche_est_active(monkeypatch):
    monkeypatch.setenv("RECHERCHE_WEB", "true")
    settings.cache_clear()
    assert not relire_avec(monkeypatch, "Brouillon", "Final").startswith(">")


def test_mode_simule_de_bout_en_bout(monkeypatch):
    monkeypatch.setenv("GENERATEUR", "simule")
    settings.cache_clear()
    monkeypatch.setattr(generation, "autorise", lambda _: True)

    async def parcours():
        cle, _, _ = await generation.choisir_agent("Fais un audit SEO du site", "")
        brouillon, _ = await generation.executer_agent(cle, "audit", "", "")
        return cle, (await generation.relire(cle, "audit", "", brouillon))[0]

    cle, final = asyncio.run(parcours())
    assert cle == "seo"
    assert "Audit SEO" in final
    assert "Relu et validé" in final


def test_database_url_est_obligatoire(monkeypatch):
    monkeypatch.delenv("DATABASE_URL")
    settings.cache_clear()
    with pytest.raises(ValueError):
        settings()


def test_en_mode_gemini_le_poste_par_defaut_revient_a_gemini(client):
    client.reponse = reponse_gemini("Livrable Gemini")

    async def jamais():
        raise AssertionError

    texte, joueur = asyncio.run(generation.jouer("claude", "Consigne", "Demande", jamais))
    assert (texte, joueur) == ("Livrable Gemini", "gemini")


def test_gemini_voit_les_images_et_sa_consommation_est_notee(client):
    client.reponse = reponse_gemini()
    client.reponse.usage_metadata = SimpleNamespace(prompt_token_count=10, candidates_token_count=4, thoughts_token_count=3)
    with generation_collecte() as appels:
        appeler(images=(b"jpeg",))
    assert client.dernier_appel["contents"][0].inline_data.data == b"jpeg"
    assert (appels[0].fournisseur, appels[0].tokens_entree, appels[0].tokens_sortie) == ("gemini", 10, 7)
