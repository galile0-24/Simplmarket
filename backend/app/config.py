"""Configuration, exclusivement par variables d'environnement (ou un fichier .env en développement)."""
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Obligatoire : aucun identifiant de base dans le code (facteur III des 12-factors).
    database_url: str
    redis_url: str = "redis://localhost:6379/0"
    # Connexions PostgreSQL gardées ouvertes par processus (API ou worker), et surplus autorisé en pointe.
    # Total à surveiller : (db_pool + db_pool_debordement) x nombre de processus < max_connections de PostgreSQL.
    db_pool: int = 10
    db_pool_debordement: int = 10

    # Comptes : durée d'une connexion, et cookie réservé au HTTPS (à activer en production).
    duree_session_jours: int = 30
    cookie_securise: bool = False

    # « simule » : aucun appel payant, chaque étape attend quelques secondes et renvoie un gabarit.
    # « gemini » (ou « claude ») : chaque agent appelle le modèle (avec recherche web pour certains).
    generateur: Literal["simule", "gemini", "claude"] = "simule"
    duree_etape_simulee: float = 3.0
    gemini_api_key: str = ""
    modele_gemini: str = "gemini-3.5-flash-lite"
    # Recherche Google des agents : non disponible sur l'offre gratuite des modèles Gemini 3.
    recherche_web: bool = True
    effort: Literal["low", "medium", "high"] = "medium"
    # Claude, remplaçant facultatif (ou modèle principal si FOURNISSEUR_PRINCIPAL=claude).
    anthropic_api_key: str = ""
    modele: str = "claude-haiku-5-5"
    # Modèle Claude plus léger quand un client a utilisé l'essentiel de son budget IA du mois.
    modele_leger: str = "claude-haiku-5-5"
    # Budget IA de sécurité (dollars) tant que le client n'a pas fixé le sien.
    abonnement_base_usd: float = 3.0
    # Modèle qui joue les postes des experts (superviseur, experts, relecture) : gemini, claude, deepseek ou openai.
    # Les autres restent remplaçants en cas de panne, s'ils ont une clé d'API.
    fournisseur_principal: str = "gemini"

    # Remplaçants : d'autres modèles qui peuvent jouer un poste à la place du modèle principal
    # (API compatibles OpenAI). Sans clé, le remplaçant reste sur le banc.
    deepseek_api_key: str = ""
    modele_deepseek: str = "deepseek-chat"
    openai_api_key: str = ""
    modele_openai: str = "gpt-5-mini"
    # Mode simulé : fournisseur qui « tombe en panne », pour voir un remplaçant entrer automatiquement.
    panne_simulee: str = ""

    # Équipe de la semaine (UEFA / grands championnats), lue chaque lundi par Claude avec la recherche web.
    # Nécessite une clé Claude ; quelques centimes par semaine.
    equipe_semaine: bool = True

    # Budget mensuel d'IA en dollars, pour suivre les crédits dans le tableau de bord (0 : pas de budget).
    budget_mensuel_usd: float = 0

    # Crédits prépayés par modèle, rechargés par Stripe Checkout. Sans clé Stripe, la facturation est désactivée.
    stripe_secret_key: str = ""
    # Secret de signature du webhook (tableau de bord Stripe ou « stripe listen »).
    stripe_webhook_secret: str = ""
    # Marge de l'agence ajoutée au prix public de chaque appel décompté (0.30 = 30 %).
    marge_credits: float = 0.30
    # Conversion des prix publics (en dollars) en euros pour le décompte.
    taux_usd_eur: float = 0.92
    # Montants proposés en un clic (euros) ; tout montant de 5 à 500 € reste possible.
    packs_credits: str = "10,25,50,100"
    # Facture mensuelle (paiement après usage) : TVA appliquée et délai de paiement sans moyen enregistré.
    tva: float = 0.20
    delai_paiement_jours: int = 15
    # Alertes de budget par e-mail (facultatif ; sans serveur SMTP, les alertes restent dans l'appli).
    smtp_hote: str = ""
    smtp_port: int = 587
    smtp_utilisateur: str = ""
    smtp_mot_de_passe: str = ""
    smtp_expediteur: str = ""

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
    # Connexion des clients avec un compte externe. Google réutilise l'application OAuth ci-dessus (ajouter
    # l'URI {url_interface}/api/auth/externe/google/retour) ; Microsoft : application Entra ID multi-locataires ;
    # Apple : identifiant de services, équipe, clé « Sign in with Apple » (.p8). Vide : bouton masqué.
    connexion_google: bool = True
    microsoft_client_id: str = ""
    microsoft_client_secret: str = ""
    apple_client_id: str = ""
    apple_team_id: str = ""
    apple_key_id: str = ""
    apple_private_key: str = ""
    # Adresse de l'interface, où l'on revient après la connexion Google.
    url_interface: str = "http://localhost:8080"
    # Images des clients : dossier local (en attendant un stockage cloud) et place maximale par client.
    dossier_medias: str = "/donnees/medias"
    medias_quota_mo: int = 500
    # Adresse HTTPS par laquelle Facebook, Instagram et TikTok viennent lire les images. Vide : pas de publication d'image envoyée.
    url_publique: str = ""
    # Google Ads : jeton développeur (centre API du compte administrateur) et compte où créer les campagnes.
    google_ads_developer_token: str = ""
    google_ads_customer_id: str = ""
    # Compte administrateur (MCC) par lequel on accède au compte client, s'il y en a un.
    google_ads_login_customer_id: str = ""
    google_ads_api_version: str = "v23"
    # PageSpeed Insights fonctionne sans clé, avec un quota plus faible.
    pagespeed_api_key: str = ""

    # Meta (Page Facebook, Instagram professionnel, Meta Ads) : application créée sur developers.facebook.com.
    meta_app_id: str = ""
    meta_app_secret: str = ""
    meta_redirect_uri: str = "http://localhost:8080/api/reseaux/meta/retour"
    meta_api_version: str = "v24.0"
    # Webhook Meta (commentaires et messages en direct) : jeton choisi par vous, saisi aussi dans l'appli Meta.
    meta_webhook_jeton: str = ""
    # Boîte de réception : messages gardés au plus par client et par jour (protection contre le spam).
    boite_quota_jour: int = 2000
    # LinkedIn (page entreprise, LinkedIn Ads) : application créée sur linkedin.com/developers.
    linkedin_client_id: str = ""
    linkedin_client_secret: str = ""
    linkedin_redirect_uri: str = "http://localhost:8080/api/reseaux/linkedin/retour"
    # Version mensuelle de l'API LinkedIn (AAAAMM), chacune est maintenue environ un an.
    linkedin_api_version: str = "202609"
    # TikTok (publication et statistiques) : application créée sur developers.tiktok.com.
    tiktok_client_key: str = ""
    tiktok_client_secret: str = ""
    tiktok_redirect_uri: str = "http://localhost:8080/api/reseaux/tiktok/retour"
    # Vrai : publication directe (privée tant que TikTok n'a pas validé l'application).
    # Faux : le post arrive en brouillon dans l'appli TikTok du client, qui le publie lui-même.
    tiktok_publication_directe: bool = False
    # Pays ciblé par défaut par les campagnes Meta et LinkedIn (code ISO).
    pays_ciblage: str = "FR"

    # Au-delà de cette durée, une tâche est considérée comme perdue et un autre worker la reprend.
    # Un agent qui fait des recherches web peut travailler plusieurs minutes.
    job_timeout: int = 600
    max_tentatives: int = 5
    jobs_par_worker: int = 5

    # Archives des livrables approuvés (Blob Storage). Vide : pas d'archivage (développement, tests).
    # L'accès se fait par l'identité managée du pod : aucune clé n'est configurée.
    stockage_url: str = ""
    conteneur_livrables: str = "livrables"


@lru_cache
def settings() -> Settings:
    return Settings()
