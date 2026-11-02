"""Configuration, exclusivement par variables d'environnement (ou un fichier .env en développement)."""
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Obligatoire : aucun identifiant de base dans le code (facteur III des 12-factors).
    database_url: str
    redis_url: str = "redis://localhost:6379/0"

    # « simule » : aucun appel payant, chaque étape attend quelques secondes et renvoie un gabarit.
    # « claude » / « gemini » : chaque agent appelle ce modèle (avec recherche web pour certains).
    generateur: Literal["simule", "claude", "gemini"] = "simule"
    duree_etape_simulee: float = 3.0
    anthropic_api_key: str = ""
    modele: str = "claude-opus-5-5"
    gemini_api_key: str = ""
    modele_gemini: str = "gemini-3.5-flash-lite"
    # Recherche Google des agents Gemini : non disponible sur l'offre gratuite des modèles Gemini 3.
    recherche_web: bool = True
    effort: Literal["low", "medium", "high"] = "medium"

    # Au-delà de cette durée, une tâche est considérée comme perdue et un autre worker la reprend.
    # Un agent qui fait des recherches web peut travailler plusieurs minutes.
    job_timeout: int = 600
    max_tentatives: int = 5
    jobs_par_worker: int = 5
    port_metriques_worker: int = 9100


@lru_cache
def settings() -> Settings:
    return Settings()
