"""Base PostgreSQL : la table des tâches de génération."""
import asyncio
import logging
import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .config import settings

log = logging.getLogger(__name__)

STATUTS_FINAUX = ("termine", "echec")


class Base(DeclarativeBase):
    pass


class Job(Base):
    __tablename__ = "jobs"
    # Récupère les valeurs calculées par PostgreSQL (dates) dès l'écriture, sans relecture.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    sujet: Mapped[str] = mapped_column(String(500))
    format: Mapped[str] = mapped_column(String(20))
    # en_attente -> en_cours -> termine | echec
    statut: Mapped[str] = mapped_column(String(20), default="en_attente", index=True)
    # Une entrée par étape terminée : {nom, pod, debut, fin, sortie}.
    # C'est le point de reprise : un worker qui reprend la tâche saute les étapes déjà faites.
    etapes: Mapped[list] = mapped_column(JSONB, default=list)
    resultat: Mapped[str | None] = mapped_column(Text)
    erreur: Mapped[str | None] = mapped_column(Text)
    pod_api: Mapped[str] = mapped_column(String(255))
    tentatives: Mapped[int] = mapped_column(default=0)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    maj_le: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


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
                await conn.run_sync(Base.metadata.create_all)
            return
        except OSError as e:
            if essai == essais:
                raise
            log.warning("Base injoignable (%s), nouvel essai dans 2 s (%d/%d)", e, essai, essais)
            await asyncio.sleep(2)
