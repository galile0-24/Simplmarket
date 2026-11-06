"""Base PostgreSQL : les tâches confiées aux agents, le profil de marque et la roadmap de chaque agent."""
import asyncio
import logging
import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, String, Text, func, insert, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .agents import AGENTS
from .config import settings

log = logging.getLogger(__name__)

STATUTS_FINAUX = ("termine", "echec")


class Base(DeclarativeBase):
    pass


class Job(Base):
    """Une demande de l'utilisateur, traitée par le graphe d'agents (superviseur -> agent -> relecture)."""

    __tablename__ = "jobs"
    # Récupère les valeurs calculées par PostgreSQL (dates) dès l'écriture, sans relecture.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Les demandes successives d'un même fil de discussion partagent cet identifiant.
    conversation_id: Mapped[uuid.UUID] = mapped_column(index=True, default=uuid.uuid4)
    demande: Mapped[str] = mapped_column(Text)
    # « auto » tant que le superviseur n'a pas choisi, puis la clé de l'agent (seo, contenu…).
    agent: Mapped[str] = mapped_column(String(20), default="auto")
    # « chat » (interface) ou « charge » (test de charge, absent de la liste des conversations).
    origine: Mapped[str] = mapped_column(String(10), default="chat")
    # Profil de marque figé au moment de la demande : les agents s'en servent comme contexte.
    contexte: Mapped[str] = mapped_column(Text, default="")
    # en_attente -> en_cours -> termine | echec
    statut: Mapped[str] = mapped_column(String(20), default="en_attente", index=True)
    # Une entrée par étape terminée : {nom, pod, debut, fin, sortie}.
    # C'est le point de reprise : un worker qui reprend la tâche saute les étapes déjà faites.
    etapes: Mapped[list] = mapped_column(JSONB, default=list)
    resultat: Mapped[str | None] = mapped_column(Text)
    erreur: Mapped[str | None] = mapped_column(Text)
    # Validation humaine du livrable avant diffusion.
    approuve: Mapped[bool] = mapped_column(default=False)
    # Aperçu des publications tirées du livrable ({publications: [...]}), calculé à la première demande.
    apercu: Mapped[dict | None] = mapped_column(JSONB)
    pod_api: Mapped[str] = mapped_column(String(255))
    tentatives: Mapped[int] = mapped_column(default=0)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    maj_le: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


# Rubriques facultatives de la présentation de l'entreprise, telles que les agents les lisent.
PRESENTATION = {
    "histoire": "Histoire et valeurs",
    "offres": "Produits ou services phares",
    "zone": "Zone géographique et horaires",
    "atouts": "Points forts et chiffres clés",
    "a_eviter": "À éviter dans les contenus",
}


class Marque(Base):
    """Profil de la marque (une seule ligne, id = 1), injecté dans le contexte de chaque agent."""

    __tablename__ = "marque"

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    nom: Mapped[str] = mapped_column(Text, default="")
    site: Mapped[str] = mapped_column(Text, default="")
    secteur: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[str] = mapped_column(Text, default="")
    cible: Mapped[str] = mapped_column(Text, default="")
    ton: Mapped[str] = mapped_column(Text, default="")
    concurrents: Mapped[str] = mapped_column(Text, default="")
    # Présentation facultative, décrite par le client : {histoire, offres, zone, atouts, a_eviter}.
    presentation: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    # Habillage des agents (couche de présentation, sans effet sur leur travail ni sur en_texte).
    # Le thème appartient au profil du client : une agence qui gère plusieurs clients aura un thème par client.
    theme_id: Mapped[str] = mapped_column(Text, default="neutral", server_default="neutral")
    detected_sector: Mapped[str] = mapped_column(Text, default="", server_default="")
    # Vrai quand le client a choisi son thème lui-même : une nouvelle détection ne le change plus.
    theme_confirmed: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    # Missions proposées par la détection : [{label, role_key, brief}].
    missions_suggerees: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))

    def en_texte(self) -> str:
        champs = {
            "Marque": self.nom,
            "Site": self.site,
            "Secteur": self.secteur,
            "Description": self.description,
            "Cible": self.cible,
            "Ton de la marque": self.ton,
            "Concurrents": self.concurrents,
        }
        details = self.presentation or {}
        for cle, nom in PRESENTATION.items():
            champs[nom] = details.get(cle) or ""
        return "\n".join(f"{nom} : {valeur.strip()}" for nom, valeur in champs.items() if (valeur or "").strip())


class Objectif(Base):
    """Un objectif de la roadmap d'un agent : ce qu'il doit faire, et où il en est."""

    __tablename__ = "objectifs"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    agent: Mapped[str] = mapped_column(String(20), index=True)
    titre: Mapped[str] = mapped_column(Text)
    # a_faire -> en_cours -> fait
    statut: Mapped[str] = mapped_column(String(20), default="a_faire")
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Affectation(Base):
    """Le modèle (l'API) qui joue un joueur : Claude par défaut, ou DeepSeek, Gemini, GPT."""

    __tablename__ = "affectations"

    # Clé d'un agent, « auto » (entraîneur) ou « relecture » (gardien).
    agent: Mapped[str] = mapped_column(String(20), primary_key=True)
    # claude, deepseek, gemini ou openai
    modele: Mapped[str] = mapped_column(String(20), default="claude")


class Benchmark(Base):
    """Les benchmarks du modèle d'un fournisseur (Artificial Analysis), notés comme des attributs de carte."""

    __tablename__ = "benchmarks"

    fournisseur: Mapped[str] = mapped_column(String(20), primary_key=True)
    # {nom, slug, note, attributs: [{cle, libelle, valeur, detail}]} ; null si le modèle est introuvable.
    donnees: Mapped[dict | None] = mapped_column(JSONB)
    maj_le: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ConnexionGoogle(Base):
    """Le compte Google connecté (une seule ligne, id = 1) : Search Console et Google Ads."""

    __tablename__ = "connexion_google"

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    # Jeton de rafraîchissement OAuth : donne accès au compte tant qu'il n'est pas révoqué.
    jeton: Mapped[str] = mapped_column(Text)
    email: Mapped[str] = mapped_column(Text, default="")
    # Propriété Search Console analysée par l'agent SEO (ex. « sc-domain:exemple.fr »).
    site_search_console: Mapped[str] = mapped_column(Text, default="")
    maj_le: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class CampagneAds(Base):
    """Une campagne publicitaire (Google, Meta ou LinkedIn) créée en pause à partir d'un plan approuvé."""

    __tablename__ = "campagnes_ads"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(index=True)
    # google, meta ou linkedin
    plateforme: Mapped[str] = mapped_column(String(20), default="google", server_default="google")
    nom: Mapped[str] = mapped_column(Text)
    # Identifiant de la campagne chez la régie (ressource Google Ads, id Meta, URN LinkedIn).
    ressource: Mapped[str] = mapped_column(Text)
    # Plan envoyé : budget, mots-clés, titres, descriptions, URL.
    plan: Mapped[dict] = mapped_column(JSONB)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ConnexionReseau(Base):
    """Un compte Meta ou LinkedIn connecté, et la page / le compte publicitaire choisis par le client."""

    __tablename__ = "connexions_reseaux"

    # meta ou linkedin
    plateforme: Mapped[str] = mapped_column(String(20), primary_key=True)
    jeton: Mapped[str] = mapped_column(Text)
    expire_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    compte: Mapped[str] = mapped_column(Text, default="")
    # Meta : page_id, page_nom, page_jeton, ig_id, ig_nom, ad_account ; LinkedIn : organisation, ad_account.
    donnees: Mapped[dict] = mapped_column(JSONB, default=dict)
    maj_le: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Publication(Base):
    """Un post approuvé, publié (ou programmé) sur Facebook, Instagram ou LinkedIn."""

    __tablename__ = "publications"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(index=True)
    # facebook, instagram ou linkedin
    plateforme: Mapped[str] = mapped_column(String(20))
    texte: Mapped[str] = mapped_column(Text)
    image_url: Mapped[str] = mapped_column(Text, default="")
    # programmee -> publiee | echec | annulee
    statut: Mapped[str] = mapped_column(String(20), default="programmee")
    programmee_le: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    publiee_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lien: Mapped[str] = mapped_column(Text, default="")
    erreur: Mapped[str | None] = mapped_column(Text)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Credit(Base):
    """Le crédit prépayé d'un modèle (un par fournisseur), décompté à chaque appel en mode réel."""

    __tablename__ = "credits"

    fournisseur: Mapped[str] = mapped_column(String(20), primary_key=True)
    solde_eur: Mapped[float] = mapped_column(default=0)
    # Solde juste après la dernière recharge : base du pourcentage restant.
    reference_eur: Mapped[float] = mapped_column(default=0)
    total_recharge_eur: Mapped[float] = mapped_column(default=0)
    maj_le: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Recharge(Base):
    """Un achat de crédit par Stripe Checkout ; le crédit n'est ajouté qu'une fois le paiement confirmé."""

    __tablename__ = "recharges"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    fournisseur: Mapped[str] = mapped_column(String(20))
    montant_eur: Mapped[float] = mapped_column()
    # en_attente -> payee | abandonnee
    statut: Mapped[str] = mapped_column(String(20), default="en_attente")
    stripe_session: Mapped[str | None] = mapped_column(Text, unique=True)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    payee_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Facture Stripe de la recharge (PDF), connue après le paiement.
    facture_pdf: Mapped[str | None] = mapped_column(Text)


class CompteFacturation(Base):
    """Le client Stripe de l'agence et ses informations de facturation (une seule ligne, id = 1)."""

    __tablename__ = "compte_facturation"

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    stripe_client: Mapped[str | None] = mapped_column(Text)
    raison_sociale: Mapped[str] = mapped_column(Text, default="")
    email: Mapped[str] = mapped_column(Text, default="")
    adresse: Mapped[str] = mapped_column(Text, default="")
    code_postal: Mapped[str] = mapped_column(Text, default="")
    ville: Mapped[str] = mapped_column(Text, default="")
    pays: Mapped[str] = mapped_column(String(2), default="FR")
    tva_intracom: Mapped[str] = mapped_column(Text, default="")
    # Moyen de paiement prélevé pour la facture mensuelle (identifiant Stripe), et taux de TVA Stripe.
    moyen_defaut: Mapped[str | None] = mapped_column(Text)
    taux_tva_stripe: Mapped[str | None] = mapped_column(Text)
    maj_le: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Facture(Base):
    """La facture d'un mois : la consommation qui n'a pas été payée par un crédit prépayé."""

    __tablename__ = "factures"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # AAAA-MM
    periode: Mapped[str] = mapped_column(String(7), unique=True)
    numero: Mapped[str] = mapped_column(Text, default="")
    montant_ht: Mapped[float] = mapped_column()
    tva: Mapped[float] = mapped_column()
    montant_ttc: Mapped[float] = mapped_column()
    # a_payer -> payee | echec
    statut: Mapped[str] = mapped_column(String(20), default="a_payer")
    lignes: Mapped[list] = mapped_column(JSONB, default=list)
    stripe_facture: Mapped[str | None] = mapped_column(Text, unique=True)
    lien: Mapped[str] = mapped_column(Text, default="")
    pdf: Mapped[str] = mapped_column(Text, default="")
    erreur: Mapped[str | None] = mapped_column(Text)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    payee_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AlerteBudget(Base):
    """Un seuil de dépense mensuelle : prévient une fois par mois quand il est franchi."""

    __tablename__ = "alertes_budget"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    seuil_eur: Mapped[float] = mapped_column()
    par_email: Mapped[bool] = mapped_column(default=False)
    # Mois (AAAA-MM) et moment du dernier franchissement.
    periode_declenchee: Mapped[str | None] = mapped_column(String(7))
    declenchee_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Consommation(Base):
    """Un appel à un modèle d'IA : tokens, recherches web et coût estimé, pour le tableau de bord."""

    __tablename__ = "consommation"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # mission, test de charge, détection du site, aperçu, Google Ads, équipe de la semaine
    source: Mapped[str] = mapped_column(String(40), index=True)
    job_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    fournisseur: Mapped[str] = mapped_column(String(20))
    modele: Mapped[str] = mapped_column(Text)
    tokens_entree: Mapped[int] = mapped_column(default=0)
    tokens_sortie: Mapped[int] = mapped_column(default=0)
    tokens_cache: Mapped[int] = mapped_column(default=0)
    recherches_web: Mapped[int] = mapped_column(default=0)
    # Estimation en dollars d'après les prix publics ; null si le prix du modèle est inconnu.
    cout_usd: Mapped[float | None] = mapped_column()
    # Montant décompté du crédit du client (prix public converti en euros + marge) ; null hors facturation.
    facture_eur: Mapped[float | None] = mapped_column()
    # « credit » (décompté d'un crédit prépayé) ou « facture » (sur la facture du mois) ; null hors facturation.
    paye_par: Mapped[str | None] = mapped_column(String(10))
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class Semaine(Base):
    """Une recherche de l'équipe de la semaine : son état, sa source et la période couverte."""

    __tablename__ = "semaines"
    __mapper_args__ = {"eager_defaults": True}

    # Dernier jour de la période de 7 jours couverte.
    jusquau: Mapped[date] = mapped_column(Date, primary_key=True)
    # en_cours -> pret | echec
    statut: Mapped[str] = mapped_column(String(20), default="en_cours")
    # D'où vient l'équipe (ex. « UEFA – Ligue des champions, journée 3 ») et la page lue.
    source: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(Text, default="")
    erreur: Mapped[str | None] = mapped_column(Text)
    maj_le: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class JoueurSemaine(Base):
    """Un joueur (ou l'entraîneur) de l'équipe de la semaine, placé au poste d'un agent ou sur le banc."""

    __tablename__ = "joueurs_semaine"

    jusquau: Mapped[date] = mapped_column(Date, primary_key=True)
    # Place : clé d'un agent, « relecture » (gardien), « auto » (entraîneur) ou « banc_<fournisseur> ».
    role: Mapped[str] = mapped_column(String(20), primary_key=True)
    nom: Mapped[str] = mapped_column(Text)
    photo: Mapped[str] = mapped_column(Text, default="")
    club: Mapped[str] = mapped_column(Text, default="")
    # G, D, M, A, ou E pour l'entraîneur.
    poste: Mapped[str] = mapped_column(String(1))
    # Pour l'entraîneur : pourquoi il a été choisi.
    detail: Mapped[str] = mapped_column(Text, default="")


def creer_moteur() -> AsyncEngine:
    return create_async_engine(settings().database_url, pool_pre_ping=True)


def creer_sessions(moteur: AsyncEngine) -> async_sessionmaker:
    return async_sessionmaker(moteur, expire_on_commit=False)


async def initialiser(moteur: AsyncEngine, essais: int = 15) -> None:
    """Crée les tables. Attend la base si elle n'est pas encore prête (démarrage d'un cluster)."""
    for essai in range(1, essais + 1):
        try:
            async with moteur.begin() as conn:
                # Plusieurs pods démarrent en même temps : un verrou évite qu'ils créent la table ensemble.
                await conn.execute(text("SELECT pg_advisory_xact_lock(4242)"))
                # Base créée par la première version (colonnes sujet/format) : on la met de côté sans rien effacer.
                await conn.execute(text(
                    "DO $$ BEGIN "
                    "IF EXISTS (SELECT 1 FROM information_schema.columns "
                    "WHERE table_name = 'jobs' AND column_name = 'sujet') "
                    "THEN ALTER TABLE jobs RENAME TO jobs_v1; "
                    "ALTER INDEX IF EXISTS jobs_pkey RENAME TO jobs_v1_pkey; "
                    "ALTER INDEX IF EXISTS ix_jobs_statut RENAME TO ix_jobs_v1_statut; END IF; END $$"
                ))
                await conn.run_sync(Base.metadata.create_all)
                # Colonnes ajoutées au profil de marque après sa création : create_all ne modifie pas une table existante.
                for colonne in (
                    "theme_id TEXT NOT NULL DEFAULT 'neutral'",
                    "detected_sector TEXT NOT NULL DEFAULT ''",
                    "theme_confirmed BOOLEAN NOT NULL DEFAULT false",
                    "missions_suggerees JSONB NOT NULL DEFAULT '[]'::jsonb",
                ):
                    await conn.execute(text(f"ALTER TABLE marque ADD COLUMN IF NOT EXISTS {colonne}"))
                await conn.execute(text("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS apercu JSONB"))
                await conn.execute(text("ALTER TABLE consommation ADD COLUMN IF NOT EXISTS facture_eur DOUBLE PRECISION"))
                await conn.execute(text("ALTER TABLE consommation ADD COLUMN IF NOT EXISTS paye_par VARCHAR(10)"))
                await conn.execute(text("ALTER TABLE recharges ADD COLUMN IF NOT EXISTS facture_pdf TEXT"))
                await conn.execute(text(
                    "ALTER TABLE marque ADD COLUMN IF NOT EXISTS presentation JSONB NOT NULL DEFAULT '{}'::jsonb"
                ))
                await conn.execute(text(
                    "ALTER TABLE campagnes_ads ADD COLUMN IF NOT EXISTS plateforme TEXT NOT NULL DEFAULT 'google'"
                ))
                # Première installation : chaque agent démarre avec les objectifs de sa fiche.
                if await conn.scalar(select(func.count()).select_from(Objectif)) == 0:
                    await conn.execute(insert(Objectif), [
                        {"id": uuid.uuid4(), "agent": a.cle, "titre": titre}
                        for a in AGENTS.values() for titre in a.objectifs
                    ])
            return
        except OSError as e:
            if essai == essais:
                raise
            log.warning("Base injoignable (%s), nouvel essai dans 2 s (%d/%d)", e, essai, essais)
            await asyncio.sleep(2)
