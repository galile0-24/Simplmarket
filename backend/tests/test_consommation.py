"""Consommation d'IA : collecte des appels, coût estimé, et lecture de l'usage renvoyé par les modèles.

Lancement : python -m pytest tests
"""
import asyncio
from types import SimpleNamespace

import httpx
import pytest

from app import consommation, generation
from app.config import settings
from app.consommation import Appel, collecte, cout, noter


class SessionVide:
    """Session sans benchmark : les prix des autres fournisseurs sont inconnus."""

    def __init__(self, donnees=None):
        self.donnees = donnees

    async def get(self, modele, cle):
        return SimpleNamespace(donnees=self.donnees) if self.donnees else None


def test_collecte_seulement_dans_le_bloc():
    noter(Appel("claude", "claude-opus-5-5", 1, 1))
    with collecte() as appels:
        noter(Appel("claude", "claude-opus-5-5", 1000, 200))

        async def sous_tache():
            noter(Appel("deepseek", "deepseek-chat", 10, 5))

        asyncio.run(sous_tache())
    noter(Appel("claude", "claude-opus-5-5", 1, 1))
    assert [a.fournisseur for a in appels] == ["claude", "deepseek"]


def test_cout_claude_avec_recherches_et_cache():
    appel = Appel("claude", "claude-opus-5-5", 1_000_000, 100_000, tokens_cache=500_000, recherches_web=3)
    # 4 $ + 2 $ + 0,10 $ + 3 recherches à 0,01 $
    assert asyncio.run(cout(SessionVide(), appel)) == pytest.approx(6.13)


def test_cout_tarif_public_puis_benchmarks():
    appel = Appel("deepseek", "deepseek-chat", 2_000_000, 1_000_000)
    # Sans benchmark : tarif public relevé à la main (0,28 $ et 0,42 $ par million de tokens).
    assert asyncio.run(cout(SessionVide(), appel)) == pytest.approx(0.98)
    session = SessionVide({"prix_entree": 0.5, "prix_sortie": 1.5})
    assert asyncio.run(cout(session, appel)) == pytest.approx(2.5)
    assert asyncio.run(cout(SessionVide(), Appel("openai", "gpt", 1_000_000, 0))) is None


def test_usage_note_pour_claude_y_compris_apres_une_pause(monkeypatch):
    reponses = [
        SimpleNamespace(stop_reason="pause_turn", model="claude-opus-5-5", content=[],
                        usage=SimpleNamespace(input_tokens=100, cache_creation_input_tokens=20, output_tokens=30,
                                              cache_read_input_tokens=0,
                                              server_tool_use=SimpleNamespace(web_search_requests=2))),
        SimpleNamespace(stop_reason="end_turn", model="claude-opus-5-5",
                        content=[SimpleNamespace(type="text", text="Fini")],
                        usage=SimpleNamespace(input_tokens=150, cache_creation_input_tokens=None, output_tokens=40,
                                              cache_read_input_tokens=50, server_tool_use=None)),
    ]

    async def creer(**kwargs):
        return reponses.pop(0)

    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=creer)))
    monkeypatch.setattr(generation.anthropic, "AsyncAnthropic", lambda **kw: client)
    with collecte() as appels:
        assert asyncio.run(generation.appeler_claude("système", "demande", outils=("web_search",))) == "Fini"
    assert [(a.tokens_entree, a.tokens_sortie, a.tokens_cache, a.recherches_web) for a in appels] == [
        (120, 30, 0, 2),
        (150, 40, 50, 0),
    ]


def test_usage_note_pour_un_remplacant(monkeypatch):
    settings().deepseek_api_key = "test"

    def repondre(requete):
        return httpx.Response(200, json={
            "model": "deepseek-v4", "usage": {"prompt_tokens": 70, "completion_tokens": 25},
            "choices": [{"message": {"content": "Bonjour"}}],
        })

    original = httpx.AsyncClient
    monkeypatch.setattr(generation.httpx, "AsyncClient",
                        lambda **kw: original(transport=httpx.MockTransport(repondre), **kw))
    with collecte() as appels:
        assert asyncio.run(generation.appeler_compatible("deepseek", "système", "demande")) == "Bonjour"
    assert appels == [Appel("deepseek", "deepseek-v4", 70, 25)]
    settings().deepseek_api_key = ""
