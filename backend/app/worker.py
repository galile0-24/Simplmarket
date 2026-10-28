"""Worker ARQ : exécute les tâches de génération mises en file par l'API.

Lancement : arq app.worker.WorkerSettings
Si le pod meurt en pleine tâche, ARQ la redonne à un autre worker, qui reprend
après la dernière étape enregistrée en base.
"""
import logging
import socket
import time
import uuid
from datetime import datetime, timezone

from arq import Retry
from arq.connections import RedisSettings
from prometheus_client import Counter, Histogram, start_http_server

from .config import settings
from .db import STATUTS_FINAUX, Job, creer_moteur, creer_sessions, initialiser
from .generation import ETAPES, ErreurDefinitive, ErreurTemporaire, executer_etape

log = logging.getLogger(__name__)

ETAPES_EXECUTEES = Counter("etapes_executees_total", "Étapes de génération exécutées", ["etape"])
JOBS_FINIS = Counter("jobs_finis_total", "Tâches terminées", ["statut"])
JOBS_REPRIS = Counter("jobs_repris_total", "Tâches reprises après une interruption")
DUREE_ETAPE = Histogram("duree_etape_secondes", "Durée d'une étape de génération", ["etape"])


def _maintenant() -> str:
    return datetime.now(timezone.utc).isoformat()


async def traiter_job(ctx: dict, job_id: str) -> None:
    pod = socket.gethostname()
    async with ctx["sessions"]() as session:
        job = await session.get(Job, uuid.UUID(job_id))
        if job is None or job.statut in STATUTS_FINAUX:
            return

        if job.statut == "en_cours":
            JOBS_REPRIS.inc()
            log.info("Reprise de %s après %d étape(s)", job_id, len(job.etapes))
        job.statut = "en_cours"
        job.tentatives += 1
        await session.commit()

        sorties = {e["nom"]: e["sortie"] for e in job.etapes}
        try:
            for etape in ETAPES:
                if etape in sorties:
                    continue
                debut, chrono = _maintenant(), time.monotonic()
                sorties[etape] = await executer_etape(etape, job.sujet, job.format, sorties)
                DUREE_ETAPE.labels(etape).observe(time.monotonic() - chrono)
                ETAPES_EXECUTEES.labels(etape).inc()
                # Nouvelle liste (et pas append) pour que SQLAlchemy voie le changement.
                job.etapes = [
                    *job.etapes,
                    {"nom": etape, "pod": pod, "debut": debut, "fin": _maintenant(), "sortie": sorties[etape]},
                ]
                await session.commit()
        except ErreurTemporaire as e:
            if ctx["job_try"] < settings().max_tentatives:
                raise Retry(defer=10 * ctx["job_try"]) from e
            _echouer(job, str(e))
        except ErreurDefinitive as e:
            _echouer(job, str(e))
        else:
            job.resultat = sorties[ETAPES[-1]]
            job.statut = "termine"
            JOBS_FINIS.labels("termine").inc()
        await session.commit()


def _echouer(job: Job, message: str) -> None:
    job.statut = "echec"
    job.erreur = message
    JOBS_FINIS.labels("echec").inc()


async def demarrage(ctx: dict) -> None:
    logging.basicConfig(level=logging.INFO)
    start_http_server(settings().port_metriques_worker)
    ctx["moteur"] = creer_moteur()
    await initialiser(ctx["moteur"])
    ctx["sessions"] = creer_sessions(ctx["moteur"])
    log.info("Worker prêt sur %s (générateur : %s)", socket.gethostname(), settings().generateur)


async def arret(ctx: dict) -> None:
    await ctx["moteur"].dispose()


class WorkerSettings:
    functions = [traiter_job]
    on_startup = demarrage
    on_shutdown = arret
    redis_settings = RedisSettings.from_dsn(settings().redis_url)
    job_timeout = settings().job_timeout
    max_tries = settings().max_tentatives
    max_jobs = settings().jobs_par_worker
