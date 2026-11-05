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
    pod_api: Mapped[str] = mapped_column(String(255))
    tentatives: Mapped[int] = mapped_column(default=0)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    maj_le: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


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
        return "\n".join(f"{nom} : {valeur.strip()}" for nom, valeur in champs.items() if valeur.strip())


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
    """Une campagne Google Ads créée (en pause) à partir du livrable de l'agent Publicité."""

    __tablename__ = "campagnes_ads"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(index=True)
    nom: Mapped[str] = mapped_column(Text)
    # Nom de ressource Google Ads (customers/…/campaigns/…).
    ressource: Mapped[str] = mapped_column(Text)
    # Plan envoyé : budget, mots-clés, titres, descriptions, URL.
    plan: Mapped[dict] = mapped_column(JSONB)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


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
