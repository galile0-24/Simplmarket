"""Worker ARQ : exécute le graphe d'agents pour chaque tâche mise en file par l'API.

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
from sqlalchemy import select

from .agents import AGENTS
from .config import settings
from .db import STATUTS_FINAUX, Job, creer_moteur, creer_sessions, initialiser
from .generation import ErreurDefinitive, ErreurTemporaire
from .graphe import GRAPHE

log = logging.getLogger(__name__)

ETAPES_EXECUTEES = Counter("etapes_executees_total", "Étapes des agents exécutées", ["etape"])
JOBS_FINIS = Counter("jobs_finis_total", "Tâches terminées", ["statut", "agent"])
JOBS_REPRIS = Counter("jobs_repris_total", "Tâches reprises après une interruption")
DUREE_ETAPE = Histogram(
    "duree_etape_secondes", "Durée d'une étape des agents", ["etape"],
    buckets=(1, 2, 5, 10, 20, 30, 60, 120, 300, 600),
)
# Séries créées à zéro dès le démarrage : sans elles, Prometheus ne compte pas la première tâche d'un pod.
for agent in ("auto", *AGENTS):
    for statut in STATUTS_FINAUX:
        JOBS_FINIS.labels(statut, agent)
for etape in ("superviseur", *AGENTS, "relecture"):
    ETAPES_EXECUTEES.labels(etape)
    DUREE_ETAPE.labels(etape)

# Nombre d'échanges précédents de la conversation transmis aux agents.
ECHANGES_HISTORIQUE = 3


def _maintenant() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _historique(session, job: Job) -> str:
    requete = (
        select(Job)
        .where(Job.conversation_id == job.conversation_id, Job.cree_le < job.cree_le, Job.statut == "termine")
        .order_by(Job.cree_le.desc())
        .limit(ECHANGES_HISTORIQUE)
    )
    precedents = reversed((await session.scalars(requete)).all())
    return "\n\n".join(f"Utilisateur : {j.demande}\nAgence : {j.resultat}" for j in precedents)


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

        chrono = {"debut": _maintenant(), "t": time.monotonic()}

        async def enregistrer(nom: str, sortie: str, agent: str | None) -> None:
            DUREE_ETAPE.labels(nom).observe(time.monotonic() - chrono["t"])
            ETAPES_EXECUTEES.labels(nom).inc()
            if agent:
                job.agent = agent
            # Nouvelle liste (et pas append) pour que SQLAlchemy voie le changement.
            job.etapes = [
                *job.etapes,
                {"nom": nom, "pod": pod, "debut": chrono["debut"], "fin": _maintenant(), "sortie": sortie},
            ]
            await session.commit()
            chrono.update(debut=_maintenant(), t=time.monotonic())

        etat = {
            "demande": job.demande,
            "contexte": job.contexte,
            "historique": await _historique(session, job),
            "agent": job.agent,
            "sorties": {e["nom"]: e["sortie"] for e in job.etapes},
        }
        try:
            final = await GRAPHE.ainvoke(etat, config={"configurable": {"enregistrer": enregistrer}})
        except ErreurTemporaire as e:
            if ctx["job_try"] < settings().max_tentatives:
                raise Retry(defer=10 * ctx["job_try"]) from e
            # Le détail reste dans les journaux : il ne doit pas remonter jusqu'à l'interface.
            log.warning("Tâche %s abandonnée : %s", job_id, e)
            _echouer(job, "Le service du modèle reste indisponible après plusieurs essais.")
        except ErreurDefinitive as e:
            _echouer(job, str(e))
        else:
            job.resultat = final["sorties"]["relecture"]
            job.statut = "termine"
            JOBS_FINIS.labels("termine", job.agent).inc()
        await session.commit()


def _echouer(job: Job, message: str) -> None:
    job.statut = "echec"
    job.erreur = message
    JOBS_FINIS.labels("echec", job.agent).inc()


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
