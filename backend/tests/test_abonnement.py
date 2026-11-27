"""Budget mensuel : seuils de la part IA, renouvellement et modèle léger."""
import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app import abonnement, generation
from app.config import settings


@pytest.mark.parametrize("part,mode", [(0, "normal"), (0.79, "normal"), (0.8, "allege"), (0.99, "allege"), (1.0, "pause")])
def test_seuils(part, mode):
    assert abonnement.mode_pour(part) == mode


def test_renouvellement_au_premier_du_mois_suivant():
    assert abonnement.renouvellement(datetime(2026, 11, 24, 15, tzinfo=timezone.utc)).date().isoformat() == "2026-12-01"
    assert abonnement.renouvellement(datetime(2026, 12, 31, tzinfo=timezone.utc)).date().isoformat() == "2027-01-01"


def test_budget_ia_de_securite_et_message_de_pause():
    assert abonnement.budget_ia_par_defaut() == pytest.approx(settings().abonnement_base_usd * settings().taux_usd_eur, abs=0.01)
    message = abonnement.message_pause(datetime(2026, 12, 1, tzinfo=timezone.utc))
    assert "01/12/2026" in message and "onglet Budget" in message


def test_modele_principal_configurable(monkeypatch):
    from app import worker

    r = settings()
    monkeypatch.setattr(r, "fournisseur_principal", "claude")
    assert worker.titulaires_principaux() == {}
    monkeypatch.setattr(r, "fournisseur_principal", "deepseek")
    monkeypatch.setattr(r, "deepseek_api_key", "")
    monkeypatch.setattr(r, "generateur", "claude")
    # Sans clé DeepSeek, le graphe garde Claude.
    assert worker.titulaires_principaux() == {}
    monkeypatch.setattr(r, "deepseek_api_key", "cle")
    titulaires = worker.titulaires_principaux()
    assert set(titulaires.values()) == {"deepseek"} and {"auto", "relecture", "social", "seo"} <= set(titulaires)


def test_le_mode_allege_utilise_le_modele_leger(monkeypatch):
    vus = []

    class Messages:
        async def create(self, model, **_):
            vus.append(model)
            usage = SimpleNamespace(input_tokens=1, output_tokens=1, cache_creation_input_tokens=0,
                                    cache_read_input_tokens=0, server_tool_use=None)
            return SimpleNamespace(stop_reason="end_turn", usage=usage, model=model,
                                   content=[SimpleNamespace(type="text", text="ok")])

    monkeypatch.setattr(generation.anthropic, "AsyncAnthropic",
                        lambda **_: SimpleNamespace(beta=SimpleNamespace(messages=Messages())))
    monkeypatch.setenv("MODELE", "claude-sonnet-5-5")
    settings.cache_clear()
    try:
        asyncio.run(generation.appeler_claude("s", "c"))
        jeton = generation.LEGER.set(True)
        try:
            asyncio.run(generation.appeler_claude("s", "c"))
        finally:
            generation.LEGER.reset(jeton)
    finally:
        settings.cache_clear()
    assert vus == ["claude-sonnet-5-5", settings().modele_leger]
