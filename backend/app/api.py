"""API HTTP : crée les tâches, les met en file et expose leur état.

Lancement : uvicorn app.api:app --host 0.0.0.0 --port 8000
Aucune route n'attend la génération : elles répondent tout de suite, le worker fait le travail.
"""
import socket
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Literal

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from prometheus_client import Counter, make_asgi_app
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text

from .config import settings
from .db import Job, creer_moteur, creer_sessions, initialiser

POD = socket.gethostname()
JOBS_CREES = Counter("jobs_crees_total", "Tâches de génération créées", ["format"])


@asynccontextmanager
async def cycle_de_vie(app: FastAPI):
    moteur = creer_moteur()
    await initialiser(moteur)
    app.state.moteur = moteur
    app.state.sessions = creer_sessions(moteur)
    app.state.file = await create_pool(RedisSettings.from_dsn(settings().redis_url))
    yield
    await app.state.file.aclose()
    await moteur.dispose()


app = FastAPI(title="Pilote agence marketing", lifespan=cycle_de_vie)
app.mount("/metrics", make_asgi_app())


async def session_db(request: Request):
    async with request.app.state.sessions() as session:
        yield session


Format = Literal["linkedin", "tweet", "email"]


class DemandeJob(BaseModel):
    sujet: str = Field(min_length=3, max_length=500)
    format: Format = "linkedin"


class DemandeLot(BaseModel):
    nombre: int = Field(ge=1, le=100)
    format: Format = "linkedin"


class Etape(BaseModel):
    nom: str
    pod: str
    debut: datetime
    fin: datetime
    sortie: str


class JobSortie(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    sujet: str
    format: str
    statut: str
    etapes: list[Etape]
    resultat: str | None
    erreur: str | None
    pod_api: str
    tentatives: int
    cree_le: datetime
    maj_le: datetime


async def _creer(request: Request, session, sujet: str, format: str) -> Job:
    job = Job(sujet=sujet, format=format, pod_api=POD)
    session.add(job)
    await session.commit()
    # L'identifiant ARQ est celui de la tâche : la même tâche ne peut pas être mise deux fois en file.
    await request.app.state.file.enqueue_job("traiter_job", str(job.id), _job_id=str(job.id))
    JOBS_CREES.labels(format).inc()
    return job


@app.post("/jobs", status_code=202, response_model=JobSortie)
async def creer_job(demande: DemandeJob, request: Request, session=Depends(session_db)):
    return await _creer(request, session, demande.sujet, demande.format)


@app.post("/jobs/lot", status_code=202, response_model=list[JobSortie])
async def creer_lot(demande: DemandeLot, request: Request, session=Depends(session_db)):
    """Test de charge : crée plusieurs tâches d'un coup pour voir les workers se répartir le travail."""
    return [
        await _creer(request, session, f"Test de charge n°{i}", demande.format)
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


@app.get("/info")
async def info():
    return {"pod": POD, "generateur": settings().generateur, "modele": settings().modele}


@app.get("/health")
async def sante():
    """Sonde de vie : le processus répond."""
    return {"statut": "ok", "pod": POD}


@app.get("/ready")
async def pret(request: Request, response: Response):
    """Sonde de disponibilité : PostgreSQL et Redis sont joignables."""
    verifications = {}
    try:
        async with request.app.state.moteur.connect() as conn:
            await conn.execute(text("SELECT 1"))
        verifications["postgres"] = "ok"
    except Exception as e:
        verifications["postgres"] = str(e)
    try:
        await request.app.state.file.ping()
        verifications["redis"] = "ok"
    except Exception as e:
        verifications["redis"] = str(e)

    pret_ = all(v == "ok" for v in verifications.values())
    if not pret_:
        response.status_code = 503
    return {"pret": pret_, "pod": POD, **verifications}
