"""API HTTP : crée les tâches, les met en file et expose leur état.

Lancement : uvicorn app.api:app --host 0.0.0.0 --port 8000
Aucune route n'attend les agents : elles répondent tout de suite, le worker fait le travail.
"""
import asyncio
import logging
import socket
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Literal

from arq import create_pool
from arq.connections import RedisSettings
import fastapi
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from opentelemetry.metrics import Observation
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select, text

from . import telemetrie
from .agents import AGENTS
from .config import settings
from .db import STATUTS_FINAUX, Job, Marque, creer_moteur, creer_sessions, initialiser
from .stockage import archiver

# Avant la création de l'application FastAPI : ses requêtes sont alors suivies par Application Insights.
telemetrie.configurer()

log = logging.getLogger(__name__)
POD = socket.gethostname()
JOBS_CREES = telemetrie.MESURES.create_counter("jobs_crees", description="Tâches confiées aux agents")
# Dernière mesure de la file, relue par Application Insights à chaque envoi de métriques.
FILE = {"taches": 0}
telemetrie.MESURES.create_observable_gauge(
    "jobs_en_file",
    callbacks=[lambda _: [Observation(FILE["taches"])]],
    description="Tâches en attente ou en cours (la mesure que suit KEDA)",
)


async def mesurer_file(sessions) -> None:
    while True:
        try:
            async with sessions() as session:
                requete = select(func.count()).select_from(Job).where(Job.statut.not_in(STATUTS_FINAUX))
                FILE["taches"] = await session.scalar(requete)
        except Exception:
            log.warning("Mesure de la file impossible", exc_info=True)
        await asyncio.sleep(15)


@asynccontextmanager
async def cycle_de_vie(app: FastAPI):
    moteur = creer_moteur()
    await initialiser(moteur)
    app.state.moteur = moteur
    app.state.sessions = creer_sessions(moteur)
    app.state.file = await create_pool(RedisSettings.from_dsn(settings().redis_url))
    mesure = asyncio.create_task(mesurer_file(app.state.sessions))
    yield
    mesure.cancel()
    await app.state.file.aclose()
    await moteur.dispose()


# fastapi.FastAPI, et non le FastAPI importé plus haut : configurer() l'a remplacée par la version suivie,
# qui respecte OTEL_PYTHON_FASTAPI_EXCLUDED_URLS (les sondes de Kubernetes ne sont pas envoyées).
app = fastapi.FastAPI(title="Pilote agence marketing", lifespan=cycle_de_vie)


async def session_db(request: Request):
    async with request.app.state.sessions() as session:
        yield session


ChoixAgent = Literal["auto", "contenu", "seo", "ads", "veille", "social", "reporting"]


class DemandeJob(BaseModel):
    demande: str = Field(min_length=3, max_length=20000)
    agent: ChoixAgent = "auto"
    # Absent : nouvelle conversation.
    conversation_id: uuid.UUID | None = None


class DemandeLot(BaseModel):
    nombre: int = Field(ge=1, le=100)


class Etape(BaseModel):
    nom: str
    pod: str
    debut: datetime
    fin: datetime
    sortie: str


class JobSortie(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID
    demande: str
    agent: str
    origine: str
    statut: str
    etapes: list[Etape]
    resultat: str | None
    erreur: str | None
    approuve: bool
    pod_api: str
    tentatives: int
    cree_le: datetime
    maj_le: datetime


class ConversationSortie(BaseModel):
    id: uuid.UUID
    titre: str
    agent: str
    statut: str
    maj_le: datetime


class AgentSortie(BaseModel):
    cle: str
    nom: str
    description: str
    exemples: list[str]


class MarqueEntree(BaseModel):
    nom: str = ""
    site: str = ""
    secteur: str = ""
    description: str = ""
    cible: str = ""
    ton: str = ""
    concurrents: str = ""


class MarqueSortie(MarqueEntree):
    model_config = ConfigDict(from_attributes=True)


async def _marque(session) -> Marque:
    return await session.get(Marque, 1) or Marque(id=1, **MarqueEntree().model_dump())


async def _creer(
    request: Request, session, demande: str, agent: str, conversation_id: uuid.UUID | None, origine: str = "chat"
) -> Job:
    job = Job(
        demande=demande,
        agent=agent,
        origine=origine,
        conversation_id=conversation_id or uuid.uuid4(),
        contexte=(await _marque(session)).en_texte(),
        pod_api=POD,
    )
    session.add(job)
    await session.commit()
    # L'identifiant ARQ est celui de la tâche : la même tâche ne peut pas être mise deux fois en file.
    await request.app.state.file.enqueue_job("traiter_job", str(job.id), _job_id=str(job.id))
    JOBS_CREES.add(1, {"agent": agent})
    return job


@app.post("/jobs", status_code=202, response_model=JobSortie)
async def creer_job(demande: DemandeJob, request: Request, session=Depends(session_db)):
    return await _creer(request, session, demande.demande, demande.agent, demande.conversation_id)


@app.post("/jobs/lot", status_code=202, response_model=list[JobSortie])
async def creer_lot(demande: DemandeLot, request: Request, session=Depends(session_db)):
    """Test de charge : crée plusieurs tâches d'un coup, réparties sur les six agents."""
    agents = list(AGENTS)
    return [
        await _creer(
            request, session, f"Test de charge n°{i}", agents[(i - 1) % len(agents)], None, origine="charge"
        )
        for i in range(1, demande.nombre + 1)
    ]


@app.get("/jobs", response_model=list[JobSortie])
async def lister_jobs(limite: int = 50, session=Depends(session_db)):
    requete = select(Job).order_by(Job.cree_le.desc()).limit(min(limite, 200))
    return (await session.scalars(requete)).all()


@app.get("/jobs/{job_id}", response_model=JobSortie)
async def lire_job(job_id: uuid.UUID, session=Depends(session_db)):
    job = await session.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "Tâche introuvable")
    return job


@app.post("/jobs/{job_id}/approuver", response_model=JobSortie)
async def approuver_job(job_id: uuid.UUID, session=Depends(session_db)):
    """Validation humaine du livrable : il est archivé dans Blob Storage, puis marqué approuvé."""
    job = await session.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "Tâche introuvable")
    if job.statut != "termine":
        raise HTTPException(409, "Seul un livrable terminé peut être approuvé")
    agent = AGENTS[job.agent].nom if job.agent in AGENTS else job.agent
    livrable = f"# {job.demande}\n\n*{agent}, {job.maj_le:%d/%m/%Y}*\n\n{job.resultat}\n"
    try:
        await archiver(f"{job.id}.md", livrable)
    except Exception:
        log.exception("Archivage du livrable %s impossible", job_id)
        raise HTTPException(503, "Archivage du livrable impossible : réessayez dans un instant")
    job.approuve = True
    await session.commit()
    return job


@app.get("/conversations", response_model=list[ConversationSortie])
async def lister_conversations(session=Depends(session_db)):
    requete = select(Job).where(Job.origine == "chat").order_by(Job.cree_le).limit(1000)
    conversations: dict[uuid.UUID, ConversationSortie] = {}
    for job in (await session.scalars(requete)).all():
        premiere = conversations.get(job.conversation_id)
        conversations[job.conversation_id] = ConversationSortie(
            id=job.conversation_id,
            # Le titre est la première demande ; l'état est celui de la dernière.
            titre=premiere.titre if premiere else job.demande[:80],
            agent=job.agent,
            statut=job.statut,
            maj_le=job.maj_le,
        )
    return sorted(conversations.values(), key=lambda c: c.maj_le, reverse=True)


@app.get("/conversations/{conversation_id}", response_model=list[JobSortie])
async def lire_conversation(conversation_id: uuid.UUID, session=Depends(session_db)):
    requete = select(Job).where(Job.conversation_id == conversation_id).order_by(Job.cree_le)
    return (await session.scalars(requete)).all()


@app.delete("/conversations/{conversation_id}", status_code=204)
async def supprimer_conversation(conversation_id: uuid.UUID, session=Depends(session_db)):
    await session.execute(delete(Job).where(Job.conversation_id == conversation_id))
    await session.commit()


@app.get("/agents", response_model=list[AgentSortie])
async def lister_agents():
    return [
        AgentSortie(cle=a.cle, nom=a.nom, description=a.description, exemples=list(a.exemples))
        for a in AGENTS.values()
    ]


@app.get("/marque", response_model=MarqueSortie)
async def lire_marque(session=Depends(session_db)):
    return await _marque(session)


@app.put("/marque", response_model=MarqueSortie)
async def enregistrer_marque(entree: MarqueEntree, session=Depends(session_db)):
    marque = await session.merge(Marque(id=1, **entree.model_dump()))
    await session.commit()
    return marque


@app.get("/info")
async def info():
    reglages = settings()
    modele = reglages.modele_gemini if reglages.generateur == "gemini" else "simulé"
    return {"pod": POD, "generateur": reglages.generateur, "modele": modele}


@app.get("/health")
async def sante():
    """Sonde de vie : le processus répond."""
    return {"statut": "ok", "pod": POD}


@app.get("/ready")
async def pret(request: Request, response: Response):
    """Sonde de disponibilité : PostgreSQL et Redis sont joignables."""
    # Le détail d'une panne (adresses, hôtes internes) reste dans les journaux, jamais dans la réponse.
    verifications = {}
    try:
        async with request.app.state.moteur.connect() as conn:
            await conn.execute(text("SELECT 1"))
        verifications["postgres"] = "ok"
    except Exception:
        log.warning("PostgreSQL injoignable", exc_info=True)
        verifications["postgres"] = "injoignable"
    try:
        await request.app.state.file.ping()
        verifications["redis"] = "ok"
    except Exception:
        log.warning("Redis injoignable", exc_info=True)
        verifications["redis"] = "injoignable"

    pret_ = all(v == "ok" for v in verifications.values())
    if not pret_:
        response.status_code = 503
    return {"pret": pret_, "pod": POD, **verifications}
