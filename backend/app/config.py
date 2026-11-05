"""Configuration, exclusivement par variables d'environnement (ou un fichier .env en développement)."""
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://agence:agence@localhost:5432/agence"
    redis_url: str = "redis://localhost:6379/0"

    # « simule » : aucun appel payant, chaque étape attend quelques secondes et renvoie un gabarit.
    # « claude » : chaque agent appelle l'API Claude (avec recherche web pour certains).
    generateur: Literal["simule", "claude"] = "simule"
    duree_etape_simulee: float = 3.0
    anthropic_api_key: str = ""
    modele: str = "claude-opus-5-5"
    effort: Literal["low", "medium", "high"] = "medium"

    # Remplaçants : d'autres modèles qui peuvent jouer un poste à la place de Claude
    # (API compatibles OpenAI). Sans clé, le remplaçant reste sur le banc.
    deepseek_api_key: str = ""
    modele_deepseek: str = "deepseek-chat"
    gemini_api_key: str = ""
    modele_gemini: str = "gemini-flash-latest"
    openai_api_key: str = ""
    modele_openai: str = "gpt-5-mini"
    # Mode simulé : fournisseur qui « tombe en panne », pour voir un remplaçant entrer automatiquement.
    panne_simulee: str = ""

    # Équipe de la semaine (UEFA / grands championnats), lue chaque lundi par Claude avec la recherche web.
    # Nécessite une clé Claude ; quelques centimes par semaine.
    equipe_semaine: bool = True

    # Benchmarks des modèles (stats des cartes) : clé gratuite Artificial Analysis (artificialanalysis.ai).
    artificial_analysis_key: str = ""
    # Modèle Artificial Analysis à utiliser pour un fournisseur, si la correspondance automatique se trompe.
    aa_slug_claude: str = ""
    aa_slug_deepseek: str = ""
    aa_slug_gemini: str = ""
    aa_slug_openai: str = ""

    # Google : une application OAuth (Google Cloud) pour connecter Search Console et Google Ads.
    google_client_id: str = ""
    google_client_secret: str = ""
    # À déclarer dans Google Cloud comme URI de redirection autorisée.
    google_redirect_uri: str = "http://localhost:8080/api/google/retour"
    # Adresse de l'interface, où l'on revient après la connexion Google.
    url_interface: str = "http://localhost:8080"
    # Google Ads : jeton développeur (centre API du compte administrateur) et compte où créer les campagnes.
    google_ads_developer_token: str = ""
    google_ads_customer_id: str = ""
    # Compte administrateur (MCC) par lequel on accède au compte client, s'il y en a un.
    google_ads_login_customer_id: str = ""
    google_ads_api_version: str = "v23"
    # PageSpeed Insights fonctionne sans clé, avec un quota plus faible.
    pagespeed_api_key: str = ""

    # Au-delà de cette durée, une tâche est considérée comme perdue et un autre worker la reprend.
    # Un agent qui fait des recherches web peut travailler plusieurs minutes.
    job_timeout: int = 600
    max_tentatives: int = 5
    jobs_par_worker: int = 5
    port_metriques_worker: int = 9100


@lru_cache
def settings() -> Settings:
    return Settings()
