"""API HTTP : crée les tâches, les met en file et expose leur état.

Lancement : uvicorn app.api:app --host 0.0.0.0 --port 8000
Aucune route n'attend les agents : elles répondent tout de suite, le worker fait le travail.
"""
import asyncio
import json
from types import SimpleNamespace
import logging
import re
import secrets
import socket
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from arq import create_pool
from arq.connections import RedisSettings
import fastapi
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import PlainTextResponse, RedirectResponse
from opentelemetry.metrics import Observation
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import case, delete, func, select, text

from . import telemetrie
from .agents import AGENTS
from .config import settings
from .generation import (
    FOURNISSEURS, ErreurDefinitive, ErreurTemporaire, disponible, extraire_plan_ads, modele_de, proposer_reponse,
)
from .semaine import active as semaine_active
from .stockage import archiver, stockage
from .apercu import AGENTS_PUBLIES, Apercu, FichePage, preparer, Publication as PublicationApercu
from .consommation import collecte, enregistrer as enregistrer_consommation
from .detection import MISSIONS_GENERIQUES, Detection, appliquer, detecter, meme_site, normaliser, remplacer
from .themes import CATALOGUE, CLES_INTERNES, SECTEURS_SENSIBLES, THEME_PAR_DEFAUT, Theme
from . import abonnement, audit, auth, auth_externe, boite, brevo, portefeuille, credits, diffusion, facturation, google, medias, propositions, reseaux
from .auth import exiger_connexion
from .db import Affectation, Benchmark, CampagneAds, ConnexionGoogle, ConnexionReseau, Consommation, Credit, Recharge, AlerteBudget, Facture, PRESENTATION, Job, Media, MouvementPortefeuille, Publication, JoueurSemaine, Marque, Objectif, Proposition, Semaine, STATUTS_FINAUX, cle_espace, creer_moteur, creer_sessions, initialiser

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
# Toutes les routes exigent un client connecté, sauf celles listées dans auth.PUBLIQUES.
app = fastapi.FastAPI(title="Pilote agence marketing", lifespan=cycle_de_vie, dependencies=[Depends(exiger_connexion)])
app.include_router(auth.router)
app.include_router(auth_externe.router)


async def session_db(request: Request, espace=Depends(exiger_connexion)):
    """Session limitée à l'espace du client connecté : ses requêtes ne voient que ses données."""
    async with request.app.state.sessions(info={"espace": espace}) as session:
        yield session


ChoixAgent = Literal["auto", "contenu", "seo", "ads", "veille", "social", "reporting"]


class DemandeJob(BaseModel):
    demande: str = Field(min_length=3, max_length=20000)
    agent: ChoixAgent = "auto"
    # Absent : nouvelle conversation.
    conversation_id: uuid.UUID | None = None
    # Images déjà envoyées (POST /medias) à joindre à cette demande.
    media_ids: list[uuid.UUID] = Field(default_factory=list, max_length=medias.MAX_PAR_DEMANDE)


class DemandeLot(BaseModel):
    nombre: int = Field(ge=1, le=100)


class Etape(BaseModel):
    nom: str
    pod: str
    debut: datetime
    fin: datetime
    sortie: str
    # Fournisseur qui a joué l'étape (absent pour les étapes antérieures aux remplaçants).
    modele: str | None = None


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
    outils: list[str]
    missions: list[str]


class StatsAgent(BaseModel):
    taches: int = 0
    terminees: int = 0
    echecs: int = 0
    approuvees: int = 0
    # Durée moyenne d'une tâche terminée, en secondes.
    duree_moyenne: float | None = None
    # Tâches des 7 derniers jours : la « forme » du joueur.
    recentes: int = 0
    derniere: datetime | None = None


StatutObjectif = Literal["a_faire", "en_cours", "fait"]


class ObjectifEntree(BaseModel):
    titre: str = Field(min_length=2, max_length=500)


class ObjectifModif(BaseModel):
    titre: str | None = Field(default=None, min_length=2, max_length=500)
    statut: StatutObjectif | None = None


class Remplacant(BaseModel):
    cle: str
    nom: str
    modele: str
    disponible: bool
    # Ce que ce modèle a joué aux postes des agents (titulaire ou remplaçant) : base de sa carte.
    stats: "StatsAgent"


class AffectationEntree(BaseModel):
    modele: Literal["claude", "deepseek", "gemini", "openai"]


class JoueurSemaineSortie(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    role: str
    nom: str
    photo: str
    club: str
    poste: str
    detail: str


class SemaineSortie(BaseModel):
    configuree: bool
    # Semaine affichée : la dernière trouvée avec succès.
    jusquau: date | None = None
    source: str = ""
    url: str = ""
    joueurs: list[JoueurSemaineSortie] = []
    # Dernier import tenté.
    statut: str | None = None
    erreur: str | None = None


class ObjectifSortie(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    agent: str
    titre: str
    statut: str
    cree_le: datetime


class MarqueEntree(BaseModel):
    nom: str = ""
    site: str = ""
    secteur: str = ""
    description: str = ""
    cible: str = ""
    ton: str = ""
    concurrents: str = ""
    # Présentation facultative : seules les rubriques connues sont gardées, 2 000 caractères chacune au plus.
    presentation: dict[str, str] = {}

    @field_validator("presentation")
    @classmethod
    def _rubriques(cls, valeur: dict[str, str]) -> dict[str, str]:
        return {cle: texte.strip()[:2000] for cle, texte in valeur.items() if cle in PRESENTATION and texte.strip()}


class MissionSortie(BaseModel):
    label: str
    role_key: str
    brief: str


class MarqueSortie(MarqueEntree):
    model_config = ConfigDict(from_attributes=True)

    theme_id: str = "neutral"
    detected_sector: str = ""
    theme_confirmed: bool = False
    # Missions proposées par la dernière détection (liste générique tant qu'il n'y en a pas).
    missions_suggerees: list[MissionSortie] = []
    # Identité visuelle lue sur le site.
    couleur: str | None = None
    logo_version: str | None = None
    identite_en_cours: bool = False


async def _marque(session) -> Marque:
    return await session.get(Marque, cle_espace(session)) or Marque(
        **cle_espace(session), **MarqueEntree().model_dump(),
        theme_id=THEME_PAR_DEFAUT, detected_sector="", theme_confirmed=False, missions_suggerees=[],
    )


def _identite_a_lire(marque: Marque) -> bool:
    return bool((marque.site or "").strip()) and marque.identite_site != marque.site


def _sortie_marque(marque: Marque) -> MarqueSortie:
    sortie = MarqueSortie.model_validate(marque, from_attributes=True)
    # Change avec le fichier : le navigateur recharge le logo seulement quand il est différent.
    sortie.logo_version = marque.logo_cle.rsplit("-", 1)[-1].removesuffix(".png") if marque.logo_cle else None
    sortie.identite_en_cours = _identite_a_lire(marque)
    if not sortie.missions_suggerees:
        sortie.missions_suggerees = [MissionSortie(**m.model_dump()) for m in MISSIONS_GENERIQUES]
    return sortie


async def _creer(
    request: Request, session, demande: str, agent: str, conversation_id: uuid.UUID | None, origine: str = "chat",
    media_ids: list[uuid.UUID] | None = None,
) -> Job:
    jointes: list[Media] = []
    if media_ids:
        ids = set(media_ids)
        jointes = list((await session.scalars(select(Media).where(Media.id.in_(ids), Media.job_id.is_(None)))).all())
        if len(jointes) != len(ids):
            raise HTTPException(422, "Une image jointe n'est plus disponible : ajoutez-la de nouveau")
    job = Job(
        demande=demande,
        agent=agent,
        origine=origine,
        conversation_id=conversation_id or uuid.uuid4(),
        contexte=(await _marque(session)).en_texte(),
        pod_api=POD,
    )
    session.add(job)
    await session.flush()
    for media in jointes:
        media.job_id = job.id
    await session.commit()
    # L'identifiant ARQ est celui de la tâche : la même tâche ne peut pas être mise deux fois en file.
    await request.app.state.file.enqueue_job("traiter_job", str(job.id), _job_id=str(job.id))
    JOBS_CREES.add(1, {"agent": agent})
    return job


@app.post("/jobs", status_code=202, response_model=JobSortie)
async def creer_job(demande: DemandeJob, request: Request, session=Depends(session_db)):
    return await _creer(
        request, session, demande.demande, demande.agent, demande.conversation_id, media_ids=demande.media_ids
    )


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


@app.get("/jobs/{job_id}/apercu", response_model=Apercu)
async def apercu_job(job_id: uuid.UUID, session=Depends(session_db)):
    """Les publications du livrable, pour les prévisualiser telles qu'elles seront postées."""
    job = await session.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "Tâche introuvable")
    if job.statut != "termine" or not job.resultat or job.agent not in AGENTS_PUBLIES:
        return Apercu()
    if job.apercu is None:
        with collecte() as appels:
            job.apercu = (await preparer(job.agent, job.demande, job.resultat)).model_dump()
        await enregistrer_consommation(session, appels, "aperçu", job.id)
        await session.commit()
    return Apercu.model_validate(job.apercu)


class ModificationPublication(BaseModel):
    titre: str | None = Field(default=None, max_length=300)
    texte: str = Field(default="", max_length=20000)
    hashtags: list[str] = Field(default_factory=list, max_length=30)
    titres: list[str] = Field(default_factory=list, max_length=15)
    descriptions: list[str] = Field(default_factory=list, max_length=4)
    fiche: FichePage | None = None


@app.put("/jobs/{job_id}/apercu/{index}", response_model=Apercu)
async def modifier_publication(job_id: uuid.UUID, index: int, entree: ModificationPublication, session=Depends(session_db)):
    """Le client corrige un post, un article ou une annonce avant de publier : c'est ce texte qui sera posté."""
    job = await session.get(Job, job_id)
    if job is None or job.apercu is None:
        raise HTTPException(404, "Aperçu introuvable")
    publications = list(job.apercu.get("publications", []))
    if not 0 <= index < len(publications):
        raise HTTPException(404, "Publication introuvable")
    publication = dict(publications[index])
    publication.update(
        titre=(entree.titre or "").strip() or None,
        texte=entree.texte.strip(),
        hashtags=[h.strip().lstrip("#") for h in entree.hashtags if h.strip().lstrip("#")],
        titres=[t.strip() for t in entree.titres if t.strip()],
        descriptions=[t.strip() for t in entree.descriptions if t.strip()],
    )
    if publication.get("type") == "page_facebook" and entree.fiche is not None:
        publication["fiche"] = {k: (v.strip() if v else None) for k, v in entree.fiche.model_dump().items()}
    publications[index] = publication
    # Nouveau dictionnaire : SQLAlchemy voit le changement de la colonne JSON.
    job.apercu = {**job.apercu, "publications": publications}
    await session.commit()
    return Apercu.model_validate(job.apercu)


async def _appliquer_fiche(job: Job, index: int, session) -> None:
    """Applique à la Page Facebook les changements proposés par l'expert, et le note dans l'aperçu."""
    publications = list(job.apercu.get("publications", []))
    publication = dict(publications[index])
    champs = {k: v for k, v in FichePage.model_validate(publication.get("fiche") or {}).model_dump().items() if v}
    if not champs:
        raise HTTPException(422, "Aucun changement à appliquer")
    # Facebook limite le texte « À propos » à 255 caractères.
    if "a_propos" in champs:
        champs["a_propos"] = champs["a_propos"][:255]
    await appliquer_page(session, ModificationPage(**champs))
    publication["appliquee_le"] = datetime.now(timezone.utc).isoformat()
    publications[index] = publication
    job.apercu = {**job.apercu, "publications": publications}
    await session.commit()


@app.post("/jobs/{job_id}/apercu/{index}/appliquer", response_model=Apercu)
async def appliquer_fiche(job_id: uuid.UUID, index: int, session=Depends(session_db)):
    """Le client applique à sa Page Facebook les changements proposés (description, coordonnées…)."""
    job = await session.get(Job, job_id)
    if job is None or job.apercu is None:
        raise HTTPException(404, "Aperçu introuvable")
    if not job.approuve:
        raise HTTPException(409, "Approuvez d'abord le livrable")
    publications = job.apercu.get("publications", [])
    if not 0 <= index < len(publications) or publications[index].get("type") != "page_facebook":
        raise HTTPException(404, "Modification de Page introuvable")
    await _appliquer_fiche(job, index, session)
    return Apercu.model_validate(job.apercu)


class ApprobationSortie(JobSortie):
    # Publication automatique : posts programmés à l'approbation, et réseaux laissés de côté (avec la raison).
    publications_auto: list["PublicationSortie"] = []
    publication_auto_message: str | None = None


@app.post("/jobs/{job_id}/approuver", response_model=ApprobationSortie)
async def approuver_job(job_id: uuid.UUID, request: Request, session=Depends(session_db)):
    """Validation humaine du livrable ; si le client l'a autorisé, l'expert publie aussitôt ses posts."""
    job = await session.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "Tâche introuvable")
    if job.statut != "termine":
        raise HTTPException(409, "Seul un livrable terminé peut être approuvé")
    if not job.approuve:
        # Le livrable approuvé est archivé dans Blob Storage (si l'archivage est configuré).
        agent = AGENTS[job.agent].nom if job.agent in AGENTS else job.agent
        livrable = f"# {job.demande}\n\n*{agent}, {job.maj_le:%d/%m/%Y}*\n\n{job.resultat}\n"
        try:
            await archiver(f"{job.id}.md", livrable)
        except Exception:
            log.exception("Archivage du livrable %s impossible", job_id)
            raise HTTPException(503, "Archivage du livrable impossible : réessayez dans un instant")
    deja = job.approuve
    job.approuve = True
    await session.commit()
    sortie = ApprobationSortie.model_validate(job, from_attributes=True)
    if job.agent == "social" and not deja:
        sortie.publications_auto, sortie.publication_auto_message = await _publier_a_l_approbation(job, request, session)
    return sortie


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
    jobs = list((await session.scalars(select(Job.id).where(Job.conversation_id == conversation_id))).all())
    await medias.supprimer_des_jobs(session, jobs)
    await session.execute(delete(Job).where(Job.conversation_id == conversation_id))
    await session.commit()


@app.get("/agents", response_model=list[AgentSortie])
async def lister_agents():
    return [
        AgentSortie(
            cle=a.cle,
            nom=a.nom,
            description=a.description,
            exemples=list(a.exemples),
            outils=list(a.outils),
            missions=list(a.missions),
        )
        for a in AGENTS.values()
    ]


@app.get("/banc", response_model=list[Remplacant])
async def banc(session=Depends(session_db)):
    """Le titulaire et les remplaçants ; un remplaçant sans clé d'API ne peut pas entrer en jeu."""
    stats = {cle: StatsAgent() for cle in FOURNISSEURS}
    durees: dict[str, list[float]] = {cle: [] for cle in FOURNISSEURS}
    il_y_a_7_jours = datetime.now(timezone.utc) - timedelta(days=7)
    requete = select(Job).where(Job.origine == "chat").order_by(Job.cree_le.desc()).limit(2000)
    for job in (await session.scalars(requete)).all():
        # L'étape de l'agent dit quel modèle a joué le poste (absente avant les remplaçants : Claude).
        etape = next((e for e in job.etapes if e["nom"] in AGENTS), None)
        if etape is None:
            continue
        s = stats.get(etape.get("modele") or "claude")
        if s is None:
            continue
        s.taches += 1
        s.terminees += job.statut == "termine"
        s.echecs += job.statut == "echec"
        s.approuvees += job.approuve
        s.recentes += job.cree_le > il_y_a_7_jours
        s.derniere = max(filter(None, (s.derniere, job.maj_le)))
        debut, fin = datetime.fromisoformat(etape["debut"]), datetime.fromisoformat(etape["fin"])
        durees[etape.get("modele") or "claude"].append((fin - debut).total_seconds())
    for cle, liste in durees.items():
        stats[cle].duree_moyenne = sum(liste) / len(liste) if liste else None
    return [
        Remplacant(cle=cle, nom=nom, modele=modele_de(cle), disponible=disponible(cle), stats=stats[cle])
        for cle, nom in FOURNISSEURS.items()
    ]


# Joueurs dont on peut choisir l'API : les six agents, l'entraîneur (superviseur) et le gardien (relecture).
JOUEURS = (*AGENTS, "auto", "relecture")


@app.get("/affectations", response_model=dict[str, str])
async def lire_affectations(session=Depends(session_db)):
    """Le modèle (l'API) de chaque joueur, Claude par défaut."""
    affectations = {cle: "claude" for cle in JOUEURS}
    affectations.update({a.agent: a.modele for a in await session.scalars(select(Affectation))})
    return affectations


@app.put("/affectations/{cle}", response_model=dict[str, str])
async def changer_affectation(cle: str, entree: AffectationEntree, session=Depends(session_db)):
    """Change l'API d'un joueur. Plusieurs joueurs peuvent utiliser la même."""
    if cle not in JOUEURS:
        raise HTTPException(404, "Joueur inconnu")
    if not disponible(entree.modele):
        raise HTTPException(409, f"{FOURNISSEURS[entree.modele]} n'a pas de clé d'API")
    await session.merge(Affectation(**cle_espace(session, agent=cle), modele=entree.modele))
    await session.commit()
    return await lire_affectations(session)


class BenchmarksSortie(BaseModel):
    configure: bool
    # Par fournisseur : {nom, slug, note, attributs}, ou null si son modèle est introuvable.
    fournisseurs: dict[str, dict | None] = {}
    maj_le: datetime | None = None


@app.get("/benchmarks", response_model=BenchmarksSortie)
async def lire_benchmarks(session=Depends(session_db)):
    """Benchmarks des modèles (source : Artificial Analysis), mis à jour chaque jour par le worker."""
    if not settings().artificial_analysis_key:
        return BenchmarksSortie(configure=False)
    lignes = (await session.scalars(select(Benchmark))).all()
    return BenchmarksSortie(
        configure=True,
        fournisseurs={b.fournisseur: b.donnees for b in lignes},
        maj_le=max((b.maj_le for b in lignes), default=None),
    )


@app.get("/semaine", response_model=SemaineSortie)
async def lire_semaine(session=Depends(session_db)):
    if not semaine_active():
        return SemaineSortie(configuree=False)
    derniere = await session.scalar(select(Semaine).order_by(Semaine.maj_le.desc()).limit(1))
    prete = await session.scalar(
        select(Semaine).where(Semaine.statut == "pret").order_by(Semaine.jusquau.desc()).limit(1)
    )
    sortie = SemaineSortie(
        configuree=True,
        statut=derniere.statut if derniere else None,
        erreur=derniere.erreur if derniere else None,
    )
    if prete:
        sortie.jusquau, sortie.source, sortie.url = prete.jusquau, prete.source, prete.url
        sortie.joueurs = (await session.scalars(select(JoueurSemaine).where(JoueurSemaine.jusquau == prete.jusquau))).all()
    return sortie


@app.post("/semaine/actualiser", status_code=202)
async def actualiser_semaine(request: Request):
    if not semaine_active():
        raise HTTPException(409, "Équipe de la semaine désactivée ou clé Claude absente (ANTHROPIC_API_KEY)")
    # Au plus un import manuel par minute.
    minute = datetime.now(timezone.utc).strftime("%Y%m%d%H%M")
    await request.app.state.file.enqueue_job("importer_semaine", True, _job_id=f"semaine-manuel-{minute}")
    return {"statut": "en_file"}


@app.get("/agents/stats", response_model=dict[str, StatsAgent])
async def stats_agents(session=Depends(session_db)):
    """Bilan de chaque agent sur les demandes de l'interface (hors tests de charge)."""
    termine = Job.statut == "termine"
    requete = (
        select(
            Job.agent,
            func.count().label("taches"),
            func.count().filter(termine).label("terminees"),
            func.count().filter(Job.statut == "echec").label("echecs"),
            func.count().filter(Job.approuve).label("approuvees"),
            func.avg(func.extract("epoch", Job.maj_le - Job.cree_le)).filter(termine).label("duree_moyenne"),
            func.count().filter(Job.cree_le > datetime.now(timezone.utc) - timedelta(days=7)).label("recentes"),
            func.max(Job.maj_le).label("derniere"),
        )
        .where(Job.origine == "chat", Job.agent.in_(AGENTS))
        .group_by(Job.agent)
    )
    stats = {cle: StatsAgent() for cle in AGENTS}
    for ligne in await session.execute(requete):
        stats[ligne.agent] = StatsAgent(**ligne._asdict())
    return stats


def _agent_connu(cle: str) -> str:
    if cle not in AGENTS:
        raise HTTPException(404, "Agent inconnu")
    return cle


@app.get("/agents/{cle}/activite", response_model=list[JobSortie])
async def activite_agent(cle: str, limite: int = 15, session=Depends(session_db)):
    """Ce qu'un agent a fait, du plus récent au plus ancien.

    « auto » (le coordinateur) et « relecture » interviennent sur toutes les missions : ils voient tout.
    """
    requete = select(Job).where(Job.origine == "chat").order_by(Job.cree_le.desc()).limit(min(limite, 50))
    if cle not in ("auto", "relecture"):
        requete = requete.where(Job.agent == _agent_connu(cle))
    return (await session.scalars(requete)).all()


@app.get("/agents/{cle}/objectifs", response_model=list[ObjectifSortie])
async def lister_objectifs(cle: str, session=Depends(session_db)):
    requete = select(Objectif).where(Objectif.agent == _agent_connu(cle)).order_by(Objectif.cree_le, Objectif.titre)
    return (await session.scalars(requete)).all()


@app.post("/agents/{cle}/objectifs", response_model=ObjectifSortie, status_code=201)
async def ajouter_objectif(cle: str, entree: ObjectifEntree, session=Depends(session_db)):
    objectif = Objectif(agent=_agent_connu(cle), titre=entree.titre.strip())
    session.add(objectif)
    await session.commit()
    return objectif


@app.patch("/objectifs/{objectif_id}", response_model=ObjectifSortie)
async def modifier_objectif(objectif_id: uuid.UUID, entree: ObjectifModif, session=Depends(session_db)):
    objectif = await session.get(Objectif, objectif_id)
    if objectif is None:
        raise HTTPException(404, "Objectif introuvable")
    if entree.titre is not None:
        objectif.titre = entree.titre.strip()
    if entree.statut is not None:
        objectif.statut = entree.statut
    await session.commit()
    return objectif


@app.delete("/objectifs/{objectif_id}", status_code=204)
async def supprimer_objectif(objectif_id: uuid.UUID, session=Depends(session_db)):
    await session.execute(delete(Objectif).where(Objectif.id == objectif_id))
    await session.commit()


# --- Audit public : conseil de modèle et de crédit, RGPD d'abord -----------------------------------


class VitrineSortie(BaseModel):
    fournisseurs: list[audit.Fournisseur]
    packs: list[int]
    mode_demo: bool


@app.get("/audit/fournisseurs", response_model=VitrineSortie)
async def audit_fournisseurs():
    """Les modèles proposés, du plus protecteur des données au moins protecteur (page publique)."""
    return VitrineSortie(fournisseurs=audit.fournisseurs(), packs=credits.packs(),
                         mode_demo=settings().generateur == "simule")


@app.post("/audit", response_model=audit.Conseil)
async def faire_audit(demande: audit.DemandeAudit):
    return audit.conseiller(demande)


class CatalogueSortie(BaseModel):
    themes: list[Theme]
    defaut: str
    sensitive_sectors: list[str]
    # Clé de rôle des thèmes -> clé interne de l'agent (le graphe garde ses clés).
    cles_internes: dict[str, str]


@app.get("/themes", response_model=CatalogueSortie)
async def lister_themes():
    """Catalogue des habillages : seuls les intitulés, personnages et visuels changent d'un thème à l'autre."""
    return CatalogueSortie(
        themes=list(CATALOGUE.values()),
        defaut=THEME_PAR_DEFAUT,
        sensitive_sectors=SECTEURS_SENSIBLES,
        cles_internes=CLES_INTERNES,
    )


class DetectionEntree(BaseModel):
    url: str = Field(min_length=3, max_length=500)
    # Le client a confirmé vouloir remplacer son profil par celui de ce site (différent du sien).
    remplacer: bool = False


class DetectionSortie(Detection):
    # Champs du profil de marque qui étaient vides et viennent d'être remplis par la détection.
    champs_remplis: list[str] = []
    # Site différent de celui du profil : rien n'est lancé tant que le client n'a pas confirmé.
    confirmation_requise: bool = False
    site_actuel: str = ""


@app.post("/brand/detect-theme", response_model=DetectionSortie)
async def detecter_theme(entree: DetectionEntree, session=Depends(session_db)):
    """Détecte le secteur du client depuis son site et propose un thème ; complète les champs vides du profil.

    Pour un autre site que celui du profil, demande d'abord confirmation, puis remplace tout le profil.
    """
    marque = await _marque(session)
    autre_site = bool((marque.site or "").strip()) and not meme_site(marque.site, entree.url)
    if autre_site and not entree.remplacer:
        return DetectionSortie(
            ok=False, theme_id=marque.theme_id, suggested_missions=[], confirmation_requise=True,
            site_actuel=marque.site, mode="demo" if settings().generateur == "simule" else "reel",
            message="Ce site est différent de celui de votre profil. Voulez-vous remplacer les informations de "
                    "l'entreprise par celles de ce site ?",
        )
    with collecte() as appels:
        resultat = DetectionSortie(**(await detecter(entree.url)).model_dump())
    await enregistrer_consommation(session, appels, "détection du site")
    if not resultat.ok:
        await session.commit()
        return resultat
    if autre_site:
        resultat.champs_remplis = remplacer(marque, resultat, normaliser(entree.url))
        resultat.message = f"Profil remplacé par celui de ce site. {resultat.message}"
    else:
        resultat.champs_remplis = appliquer(marque, resultat, normaliser(entree.url))
    # Analyser son site relit aussi son logo et sa couleur.
    marque.identite_site = None
    if marque.theme_confirmed and marque.theme_id != resultat.theme_id:
        # Le choix du client prime : le thème détecté devient une simple suggestion.
        detecte = resultat.theme_id
        resultat.theme_id = marque.theme_id
        resultat.suggested_theme_id = detecte if detecte != THEME_PAR_DEFAUT else None
        resultat.message = (
            f"Activité détectée : {resultat.sector}. Vous avez choisi le thème "
            f"« {CATALOGUE[marque.theme_id].label} » : il est conservé."
            + (f" Le thème « {CATALOGUE[detecte].label} » correspondrait aussi à votre activité."
               if resultat.suggested_theme_id else "")
        )
    await session.merge(marque)
    await session.commit()
    return resultat


class ThemeEntree(BaseModel):
    theme_id: str


@app.put("/brand/theme", response_model=MarqueSortie)
async def choisir_theme(entree: ThemeEntree, session=Depends(session_db)):
    """Le client choisit son thème : ce choix est confirmé et une nouvelle détection ne le changera plus."""
    if entree.theme_id not in CATALOGUE:
        raise HTTPException(404, "Ce thème n'existe pas")
    marque = await _marque(session)
    marque.theme_id, marque.theme_confirmed = entree.theme_id, True
    marque = await session.merge(marque)
    await session.commit()
    return _sortie_marque(marque)


@app.get("/marque", response_model=MarqueSortie)
async def lire_marque(request: Request, session=Depends(session_db)):
    marque = await _marque(session)
    if _identite_a_lire(marque):
        # Vaut pour tous les clients, anciens compris : le logo et la couleur arrivent dès que le site est connu.
        await request.app.state.file.enqueue_job(
            "importer_identite", str(marque.espace_id), _job_id=f"identite-{marque.espace_id}",
        )
    return _sortie_marque(marque)


@app.get("/marque/logo")
async def lire_logo(session=Depends(session_db)):
    marque = await _marque(session)
    if not marque.logo_cle:
        raise HTTPException(404, "Aucun logo")
    try:
        octets = await stockage().lire(marque.logo_cle)
    except OSError as e:
        raise HTTPException(404, "Aucun logo") from e
    return Response(octets, media_type="image/png",
                    headers={"Cache-Control": "private, max-age=2592000, immutable", "X-Content-Type-Options": "nosniff"})


@app.put("/marque", response_model=MarqueSortie)
async def enregistrer_marque(entree: MarqueEntree, session=Depends(session_db)):
    # Champ par champ : le thème et les missions du profil ne sont pas dans le formulaire et restent intacts.
    marque = await _marque(session)
    for champ, valeur in entree.model_dump().items():
        setattr(marque, champ, valeur)
    marque = await session.merge(marque)
    await session.commit()
    return _sortie_marque(marque)


class PartBudget(BaseModel):
    budget: float
    # IA : coût réel du mois ; publicité : part réservée par les propositions approuvées.
    utilise: float
    # Part utilisée, en pourcentage (peut dépasser 100 côté IA).
    pourcentage: int


class BudgetSortie(BaseModel):
    total: float
    ia: PartBudget
    pub: PartBudget
    # Vrai quand le client n'a pas encore fixé sa part IA (une petite enveloppe de sécurité s'applique).
    ia_par_defaut: bool
    mode: Literal["normal", "allege", "pause"]
    portefeuille_vide: bool = False
    renouvellement: datetime


class BudgetEntree(BaseModel):
    ia: float = Field(ge=0, le=1_000_000)
    pub: float = Field(ge=0, le=1_000_000)


async def _budget(session) -> BudgetSortie:
    etat = await abonnement.utilisation(session)
    pub = await propositions.solde(session)
    pourcent = lambda utilise, budget: round(utilise / budget * 100) if budget > 0 else 0
    return BudgetSortie(
        total=round(etat["budget_ia"] + pub["enveloppe"], 2),
        ia=PartBudget(budget=etat["budget_ia"], utilise=etat["depense_ia"],
                      pourcentage=round(etat["part"] * 100)),
        pub=PartBudget(budget=pub["enveloppe"], utilise=pub["reserve"], pourcentage=pourcent(pub["reserve"], pub["enveloppe"])),
        ia_par_defaut=not etat["budget_ia_fixe"], mode=etat["mode"], renouvellement=etat["renouvellement"],
        portefeuille_vide=etat["portefeuille_vide"],
    )


@app.get("/budget", response_model=BudgetSortie)
async def lire_budget(session=Depends(session_db)):
    """Budget du mois, réparti entre l'IA et la publicité, et part consommée de chacune."""
    return await _budget(session)


@app.put("/budget", response_model=BudgetSortie)
async def regler_budget(entree: BudgetEntree, session=Depends(session_db)):
    """Le client fixe son budget mensuel et sa répartition entre l'IA et la publicité."""
    marque = await _marque(session)
    marque.budget_ia_mensuel_eur = round(entree.ia, 2)
    marque.budget_pub_mensuel_eur = round(entree.pub, 2)
    await session.merge(marque)
    await session.commit()
    return await _budget(session)


@app.get("/info")
async def info():
    reglages = settings()
    modele = "simulé" if reglages.generateur == "simule" else modele_de(reglages.fournisseur_principal)
    return {"pod": POD, "generateur": reglages.generateur, "modele": modele,
            # Boutons « Continuer avec Google / Microsoft / Apple » de la fenêtre de connexion.
            "connexions_externes": auth_externe.disponibles()}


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


# --- Google : Search Console, PageSpeed, Google Ads ---------------------------------------------


class GoogleSortie(BaseModel):
    # Application OAuth configurée (GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET).
    configure: bool
    # Jeton développeur et compte client Google Ads renseignés.
    ads_configure: bool
    connecte: bool = False
    email: str = ""
    site_search_console: str = ""
    # Propriétés Search Console accessibles avec le compte connecté.
    sites: list[str] = []
    erreur: str | None = None


class SiteEntree(BaseModel):
    site: str


class PageSpeedEntree(BaseModel):
    url: str = Field(pattern=r"^https?://")


class CampagneSortie(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    nom: str
    ressource: str
    plan: dict
    cree_le: datetime
    # Lus en direct dans Google Ads (absents si le compte n'est pas joignable).
    statut: str | None = None
    budget_quotidien: float | None = None
    impressions: int | None = None
    clics: int | None = None
    cout: float | None = None
    conversions: float | None = None


async def _jeton_google(session) -> str:
    connexion = await session.get(ConnexionGoogle, cle_espace(session))
    if connexion is None:
        raise HTTPException(409, "Aucun compte Google connecté (onglet Connecteurs)")
    try:
        return await google.jeton_acces(connexion.jeton)
    except google.ErreurGoogle as e:
        raise _erreur_reseau(e) from e


@app.get("/google", response_model=GoogleSortie)
async def etat_google(session=Depends(session_db)):
    sortie = GoogleSortie(configure=google.configure(), ads_configure=google.ads_configure())
    connexion = await session.get(ConnexionGoogle, cle_espace(session))
    if connexion:
        sortie.connecte, sortie.email, sortie.site_search_console = True, connexion.email, connexion.site_search_console
        try:
            sortie.sites = await google.sites(await google.jeton_acces(connexion.jeton))
        except google.ErreurGoogle as e:
            sortie.erreur = _erreur_reseau(e).detail
    return sortie


@app.get("/google/connexion")
async def connecter_google(request: Request):
    """Redirige vers l'écran de consentement Google (Search Console en lecture, Google Ads)."""
    if not google.configure():
        raise HTTPException(409, "Application Google non configurée (GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET)")
    # Jeton anti-falsification, valable 10 minutes, vérifié au retour.
    etat = secrets.token_urlsafe(24)
    # Le jeton retient le client : le retour de Google est rattaché à son espace.
    await request.app.state.file.set(f"google-etat:{etat}", str(request.state.espace), ex=600)
    return RedirectResponse(google.url_autorisation(etat))


@app.get("/google/retour")
async def retour_google(
    request: Request, state: str = "", code: str = "", error: str = "", session=Depends(session_db)
):
    interface = settings().url_interface
    espace = await request.app.state.file.getdel(f"google-etat:{state}") if state else None
    if error or not code or not espace:
        return RedirectResponse(f"{interface}/?google=refus")
    session.info["espace"] = uuid.UUID(espace.decode() if isinstance(espace, bytes) else espace)
    try:
        jeton, email = await google.echanger_code(code)
    except google.ErreurGoogle:
        return RedirectResponse(f"{interface}/?google=erreur")
    ancienne = await session.get(ConnexionGoogle, cle_espace(session))
    await session.merge(ConnexionGoogle(
        **cle_espace(session), jeton=jeton, email=email, site_search_console=ancienne.site_search_console if ancienne else "",
    ))
    await session.commit()
    return RedirectResponse(f"{interface}/?google=ok")


@app.put("/google/site", response_model=GoogleSortie)
async def choisir_site(entree: SiteEntree, session=Depends(session_db)):
    connexion = await session.get(ConnexionGoogle, cle_espace(session))
    if connexion is None:
        raise HTTPException(409, "Aucun compte Google connecté")
    connexion.site_search_console = entree.site
    await session.commit()
    return await etat_google(session)


@app.delete("/google", status_code=204)
async def deconnecter_google(session=Depends(session_db)):
    connexion = await session.get(ConnexionGoogle, cle_espace(session))
    if connexion:
        await google.revoquer(connexion.jeton)
        await session.delete(connexion)
        await session.commit()


@app.post("/google/pagespeed")
async def tester_pagespeed(entree: PageSpeedEntree):
    """Analyse PageSpeed d'une URL (mobile), sans connexion Google."""
    try:
        return await google.pagespeed(entree.url)
    except google.ErreurGoogle as e:
        raise _erreur_reseau(e) from e


@app.get("/google-ads/campagnes", response_model=list[CampagneSortie])
async def lister_campagnes(session=Depends(session_db)):
    campagnes = (await session.scalars(select(CampagneAds).order_by(CampagneAds.cree_le.desc()))).all()
    sorties = [CampagneSortie.model_validate(c, from_attributes=True) for c in campagnes]
    connexion = await session.get(ConnexionGoogle, cle_espace(session))
    if sorties and connexion and google.ads_configure():
        try:
            mesures = await google.metriques(await google.jeton_acces(connexion.jeton), [c.ressource for c in sorties])
        except google.ErreurGoogle:
            mesures = {}
        for c in sorties:
            for cle, valeur in mesures.get(c.ressource, {}).items():
                setattr(c, cle, valeur)
    return sorties


@app.post("/jobs/{job_id}/google-ads", response_model=CampagneSortie, status_code=201)
async def creer_campagne_ads(job_id: uuid.UUID, session=Depends(session_db)):
    """Crée dans Google Ads, en pause, la campagne du livrable approuvé de l'agent Publicité."""
    job = await session.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "Tâche introuvable")
    if job.agent != "ads" or job.statut != "termine" or not job.resultat:
        raise HTTPException(409, "Seul un livrable terminé de l'agent Publicité peut devenir une campagne")
    if not job.approuve:
        raise HTTPException(409, "Approuvez d'abord le livrable")
    if not google.ads_configure():
        raise HTTPException(409, "La création de campagnes Google Ads n'est pas encore activée.")
    jeton = await _jeton_google(session)
    appels: list = []
    try:
        with collecte() as appels:
            plan = google.valider_plan(await extraire_plan_ads(job.demande, job.resultat, (await _marque(session)).site))
        ressource = await google.creer_campagne(jeton, plan)
    except (google.ErreurGoogle, ErreurDefinitive, ErreurTemporaire) as e:
        await enregistrer_consommation(session, appels, "Google Ads", job.id)
        await session.commit()
        raise HTTPException(502, str(e)) from e
    await enregistrer_consommation(session, appels, "Google Ads", job.id)
    campagne = CampagneAds(job_id=job.id, nom=plan["nom"], ressource=ressource, plan=plan)
    session.add(campagne)
    await session.commit()
    return CampagneSortie.model_validate(campagne, from_attributes=True)


# --- Tableau de bord : performances et consommation d'IA ----------------------------------------


class JourSortie(BaseModel):
    date: date
    missions: int = 0
    terminees: int = 0
    tokens: int = 0
    cout_usd: float = 0


class ExpertSortie(BaseModel):
    agent: str
    missions: int
    terminees: int
    approuvees: int
    duree_moyenne: float | None


class PosteSortie(BaseModel):
    """Consommation regroupée par source (mission, détection…) ou par modèle."""

    cle: str
    fournisseur: str | None = None
    appels: int
    tokens_entree: int
    tokens_sortie: int
    recherches_web: int
    cout_usd: float


class DashboardSortie(BaseModel):
    mode: Literal["demo", "reel"]
    jours: int
    missions: dict[str, float | int | None]
    par_jour: list[JourSortie]
    par_expert: list[ExpertSortie]
    consommation: dict[str, float | int | None]
    par_source: list[PosteSortie]
    par_modele: list[PosteSortie]


@app.get("/dashboard", response_model=DashboardSortie)
async def tableau_de_bord(jours: int = 30, session=Depends(session_db)):
    """Missions (hors tests de charge) et consommation d'IA sur les derniers jours."""
    jours = max(1, min(jours, 365))
    debut = (datetime.now(timezone.utc) - timedelta(days=jours - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    missions = (Job.origine == "chat") & (Job.cree_le >= debut)
    termine = Job.statut == "termine"
    duree = func.avg(func.extract("epoch", Job.maj_le - Job.cree_le)).filter(termine)

    total = (await session.execute(select(
        func.count(), func.count().filter(termine), func.count().filter(Job.statut == "echec"),
        func.count().filter(Job.statut.in_(("en_attente", "en_cours"))), func.count().filter(Job.approuve), duree,
    ).where(missions))).one()

    par_jour = {debut.date() + timedelta(days=i): JourSortie(date=debut.date() + timedelta(days=i)) for i in range(jours)}
    jour_job = func.date(func.timezone("UTC", Job.cree_le))
    for d, n, t in await session.execute(
        select(jour_job, func.count(), func.count().filter(termine)).where(missions).group_by(jour_job)
    ):
        if d in par_jour:
            par_jour[d].missions, par_jour[d].terminees = n, t

    periode = Consommation.cree_le >= debut
    jour_conso = func.date(func.timezone("UTC", Consommation.cree_le))
    for d, tokens, cout in await session.execute(
        select(jour_conso, func.sum(Consommation.tokens_entree + Consommation.tokens_sortie),
               func.coalesce(func.sum(Consommation.cout_usd), 0)).where(periode).group_by(jour_conso)
    ):
        if d in par_jour:
            par_jour[d].tokens, par_jour[d].cout_usd = int(tokens or 0), float(cout)

    experts = [
        ExpertSortie(agent=a, missions=n, terminees=t, approuvees=ap, duree_moyenne=dm)
        for a, n, t, ap, dm in await session.execute(
            select(Job.agent, func.count(), func.count().filter(termine), func.count().filter(Job.approuve), duree)
            .where(missions, Job.agent.in_(AGENTS)).group_by(Job.agent)
        )
    ]

    async def regrouper(*colonnes) -> list[PosteSortie]:
        lignes = await session.execute(
            select(*colonnes, func.count(), func.sum(Consommation.tokens_entree), func.sum(Consommation.tokens_sortie),
                   func.sum(Consommation.recherches_web), func.coalesce(func.sum(Consommation.cout_usd), 0))
            .where(periode).group_by(*colonnes).order_by(func.coalesce(func.sum(Consommation.cout_usd), 0).desc())
        )
        return [
            PosteSortie(cle=l[0], fournisseur=l[1] if len(colonnes) > 1 else None, appels=l[-5],
                        tokens_entree=l[-4] or 0, tokens_sortie=l[-3] or 0, recherches_web=l[-2] or 0, cout_usd=float(l[-1]))
            for l in lignes
        ]

    conso = (await session.execute(select(
        func.count(), func.coalesce(func.sum(Consommation.tokens_entree), 0), func.coalesce(func.sum(Consommation.tokens_sortie), 0),
        func.coalesce(func.sum(Consommation.tokens_cache), 0), func.coalesce(func.sum(Consommation.recherches_web), 0),
        func.coalesce(func.sum(Consommation.cout_usd), 0), func.count().filter(Consommation.cout_usd.is_(None)),
    ).where(periode))).one()
    debut_mois = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    cout_mois = await session.scalar(
        select(func.coalesce(func.sum(Consommation.cout_usd), 0)).where(Consommation.cree_le >= debut_mois)
    )
    missions_facturees, cout_missions = (await session.execute(
        select(func.count(func.distinct(Consommation.job_id)), func.coalesce(func.sum(Consommation.cout_usd), 0))
        .where(periode, Consommation.source == "mission")
    )).one()

    return DashboardSortie(
        mode="demo" if settings().generateur == "simule" else "reel",
        jours=jours,
        missions={"total": total[0], "terminees": total[1], "echecs": total[2], "en_cours": total[3],
                  "approuvees": total[4], "duree_moyenne": total[5]},
        par_jour=list(par_jour.values()),
        par_expert=experts,
        consommation={
            "appels": conso[0], "tokens_entree": conso[1], "tokens_sortie": conso[2], "tokens_cache": conso[3],
            "recherches_web": conso[4], "cout_usd": float(conso[5]), "appels_sans_prix": conso[6],
            "cout_par_mission": float(cout_missions) / missions_facturees if missions_facturees else None,
            "cout_mois": float(cout_mois or 0), "budget_mensuel": settings().budget_mensuel_usd or None,
        },
        par_source=await regrouper(Consommation.source),
        par_modele=await regrouper(Consommation.modele, Consommation.fournisseur),
    )


# --- Réseaux sociaux et régies : Meta (Facebook, Instagram, Meta Ads) et LinkedIn ------------------

PlateformeReseau = Literal["meta", "linkedin", "tiktok"]
Reseau = Literal["facebook", "instagram", "linkedin", "tiktok"]

# Connexion de chaque compte : adresse d'autorisation et échange du code reçu au retour.
AUTORISATIONS = {"meta": reseaux.meta_url_autorisation, "linkedin": reseaux.linkedin_url_autorisation,
                 "tiktok": reseaux.tiktok_url_autorisation}
ECHANGES = {"meta": reseaux.meta_echanger_code, "linkedin": reseaux.linkedin_echanger_code,
            "tiktok": reseaux.tiktok_echanger_code}
COMPTES = {"meta": reseaux.meta_comptes, "linkedin": reseaux.linkedin_comptes}


def _erreur_reseau(e: Exception) -> HTTPException:
    """Nos messages (« Choisissez votre Page… ») passent tels quels ; une réponse brute d'une API reste dans les
    journaux, et le client reçoit un message compréhensible."""
    texte = str(e)
    if re.search(r"\(\d{3}\)|injoignable", texte):
        log.warning("Service externe en erreur : %s", texte)
        return HTTPException(502, "Le service n'a pas répondu comme prévu. Réessayez dans un instant ; si cela "
                                  "continue, reconnectez le compte dans l'onglet Connecteurs.")
    return HTTPException(502, texte)


class ReseauSortie(BaseModel):
    plateforme: str
    nom: str
    # Application créée et renseignée dans .env.
    configure: bool
    connecte: bool = False
    compte: str = ""
    expire_le: datetime | None = None
    # Comptes choisis : page, Instagram, organisation, compte publicitaire.
    choix: dict[str, str | None] = {}
    # Comptes disponibles pour le choix (lus en direct).
    options: dict[str, list[dict]] = {}
    erreur: str | None = None


@app.get("/reseaux", response_model=list[ReseauSortie])
async def lister_reseaux(session=Depends(session_db)):
    sorties = []
    for plateforme, nom in reseaux.PLATEFORMES.items():
        sortie = ReseauSortie(plateforme=plateforme, nom=nom, configure=reseaux.configure(plateforme))
        c = await session.get(ConnexionReseau, cle_espace(session, plateforme=plateforme))
        if c:
            d = c.donnees
            sortie.connecte, sortie.compte, sortie.expire_le = True, c.compte, c.expire_le
            sortie.choix = {
                "meta": {"page": d.get("page_nom"), "instagram": d.get("ig_nom"), "compte_pub": d.get("ad_account")},
                "linkedin": {"organisation": d.get("organisation_nom"), "compte_pub": d.get("ad_account")},
                "tiktok": {"compte": c.compte},
            }[plateforme]
            try:
                c = await diffusion.connexion(session, plateforme)
                # TikTok : un seul compte par connexion, rien à choisir.
                options = await COMPTES[plateforme](c.jeton) if plateforme in COMPTES else {}
                # Les jetons de page restent côté serveur.
                sortie.options = {k: [{x: y for x, y in o.items() if x != "jeton"} for o in v] for k, v in options.items()}
            except reseaux.ErreurReseau as e:
                sortie.erreur = str(e)
        sorties.append(sortie)
    return sorties


@app.get("/reseaux/{plateforme}/connexion")
async def connecter_reseau(plateforme: PlateformeReseau, request: Request):
    if not reseaux.configure(plateforme):
        raise HTTPException(409, f"La connexion {reseaux.PLATEFORMES[plateforme]} n'est pas encore disponible.")
    etat = secrets.token_urlsafe(24)
    await request.app.state.file.set(f"reseau-etat:{etat}", f"{plateforme}|{request.state.espace}", ex=600)
    return RedirectResponse(AUTORISATIONS[plateforme](etat))


@app.get("/reseaux/{plateforme}/retour")
async def retour_reseau(
    plateforme: PlateformeReseau, request: Request, state: str = "", code: str = "", error: str = "",
    session=Depends(session_db),
):
    interface = f"{settings().url_interface}/?reseau={{}}&plateforme={plateforme}"
    attendu = await request.app.state.file.getdel(f"reseau-etat:{state}") if state else None
    attendu = (attendu.decode() if isinstance(attendu, bytes) else attendu) or ""
    plateforme_attendue, _, espace = attendu.partition("|")
    if error or not code or plateforme_attendue != plateforme or not espace:
        return RedirectResponse(interface.format("refus"))
    session.info["espace"] = uuid.UUID(espace)
    try:
        r = await ECHANGES[plateforme](code)
    except reseaux.ErreurReseau:
        return RedirectResponse(interface.format("erreur"))
    expire = datetime.now(timezone.utc) + timedelta(seconds=r["expire_dans"]) if r.get("expire_dans") else None
    ancienne = await session.get(ConnexionReseau, cle_espace(session, plateforme=plateforme))
    donnees = dict(ancienne.donnees) if ancienne else {}
    if r.get("rafraichissement"):
        donnees["rafraichissement"] = r["rafraichissement"]
    await session.merge(ConnexionReseau(
        **cle_espace(session, plateforme=plateforme), jeton=r["jeton"], expire_le=expire, compte=r["compte"], donnees=donnees,
    ))
    await session.commit()
    return RedirectResponse(interface.format("ok"))


class ChoixCompteEntree(BaseModel):
    page_id: str | None = None
    organisation: str | None = None
    compte_pub: str | None = None


@app.put("/reseaux/{plateforme}/compte", response_model=list[ReseauSortie])
async def choisir_compte_reseau(plateforme: PlateformeReseau, entree: ChoixCompteEntree, session=Depends(session_db)):
    """Choix de la page Facebook (et de son Instagram), de l'organisation LinkedIn et du compte publicitaire."""
    if plateforme not in COMPTES:
        raise HTTPException(409, "Rien à choisir pour ce compte")
    try:
        c = await diffusion.connexion(session, plateforme)
        options = await COMPTES[plateforme](c.jeton)
    except reseaux.ErreurReseau as e:
        raise _erreur_reseau(e) from e
    d = dict(c.donnees)
    if plateforme == "meta" and entree.page_id is not None:
        page = next((p for p in options["pages"] if p["id"] == entree.page_id), None)
        if page is None:
            raise HTTPException(404, "Page Facebook introuvable sur ce compte")
        ig = page.get("instagram") or {}
        d.update(page_id=page["id"], page_nom=page["nom"], page_jeton=page["jeton"],
                 ig_id=ig.get("id"), ig_nom=f"@{ig['username']}" if ig.get("username") else None)
    if plateforme == "linkedin" and entree.organisation is not None:
        org = next((o for o in options["organisations"] if o["id"] == entree.organisation), None)
        if org is None:
            raise HTTPException(404, "Page entreprise LinkedIn introuvable sur ce compte")
        d.update(organisation=org["id"], organisation_nom=org["nom"])
    if entree.compte_pub is not None:
        if entree.compte_pub not in [a["id"] for a in options["comptes_pub"]]:
            raise HTTPException(404, "Compte publicitaire introuvable sur ce compte")
        d["ad_account"] = entree.compte_pub
    c.donnees = d
    await session.commit()
    return await lister_reseaux(session)


class PageFacebook(BaseModel):
    nom: str = ""
    lien: str = ""
    a_propos: str = ""
    description: str = ""
    telephone: str = ""
    site: str = ""
    email: str = ""
    adresse: str = ""
    horaires: dict[str, str] = {}
    couverture: str = ""


class ModificationPage(BaseModel):
    """Seuls les champs renseignés changent ; une chaîne vide efface le champ sur la Page."""
    a_propos: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=5000)
    telephone: str | None = Field(default=None, max_length=40)
    site: str | None = Field(default=None, max_length=500)
    email: str | None = Field(default=None, max_length=200)
    horaires: dict[str, str] | None = None
    # Nouvelle photo de couverture : une image envoyée (bouton +) ou une adresse en ligne.
    couverture_media_id: uuid.UUID | None = None
    couverture_url: str | None = Field(default=None, pattern=r"^https?://")


async def _page_meta(session) -> tuple[str, str]:
    try:
        c = await diffusion.connexion(session, "meta")
    except reseaux.ErreurReseau as e:
        raise HTTPException(409, str(e)) from e
    if not c.donnees.get("page_id"):
        raise HTTPException(409, "Choisissez d'abord votre Page Facebook (onglet Connecteurs).")
    return c.donnees["page_id"], c.donnees["page_jeton"]


@app.get("/reseaux/meta/page", response_model=PageFacebook)
async def lire_page_facebook(session=Depends(session_db)):
    page_id, jeton = await _page_meta(session)
    try:
        return await reseaux.facebook_lire_page(page_id, jeton)
    except reseaux.ErreurReseau as e:
        raise _erreur_reseau(e) from e


async def appliquer_page(session, entree: ModificationPage) -> dict:
    page_id, jeton = await _page_meta(session)
    champs = entree.model_dump(exclude={"couverture_media_id"})
    if entree.couverture_media_id:
        media = await session.get(Media, entree.couverture_media_id)
        if media is None:
            raise HTTPException(404, "Image introuvable")
        medias.partager(media, datetime.now(timezone.utc))
        await session.commit()
        try:
            champs["couverture_url"] = await medias.adresse(session, f"{medias.PREFIXE}{media.id}")
        except reseaux.ErreurReseau as e:
            raise HTTPException(409, str(e)) from e
    try:
        await reseaux.facebook_modifier_page(page_id, jeton, champs)
        return await reseaux.facebook_lire_page(page_id, jeton)
    except reseaux.ErreurReseau as e:
        raise _erreur_reseau(e) from e


@app.put("/reseaux/meta/page", response_model=PageFacebook)
async def modifier_page_facebook(entree: ModificationPage, session=Depends(session_db)):
    """Le client valide lui-même chaque changement : rien ne part sans ce clic."""
    return await appliquer_page(session, entree)


@app.delete("/reseaux/{plateforme}", status_code=204)
async def deconnecter_reseau(plateforme: PlateformeReseau, session=Depends(session_db)):
    await session.execute(delete(ConnexionReseau).where(ConnexionReseau.plateforme == plateforme))
    await session.commit()


class PublierEntree(BaseModel):
    reseaux: list[Reseau] = Field(min_length=1)
    # Absent : tout de suite.
    quand: datetime | None = None
    # Adresse publique d'une image (obligatoire pour Instagram).
    image_url: str | None = Field(default=None, pattern=r"^https?://")
    # Ou une image jointe à la mission (bouton +).
    media_id: uuid.UUID | None = None


class PublicationSortie(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    job_id: uuid.UUID
    plateforme: str
    texte: str
    image_url: str
    statut: str
    programmee_le: datetime
    publiee_le: datetime | None
    lien: str
    erreur: str | None


ApprobationSortie.model_rebuild()


@app.post("/jobs/{job_id}/publier", response_model=list[PublicationSortie], status_code=201)
async def publier_job(job_id: uuid.UUID, entree: PublierEntree, request: Request, session=Depends(session_db)):
    """Publie ou programme les posts d'un livrable approuvé sur les réseaux choisis."""
    job = await session.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "Tâche introuvable")
    if not job.approuve:
        raise HTTPException(409, "Approuvez d'abord le livrable")
    posts = [p for p in (await apercu_job(job_id, session)).publications if p.type == "social"]
    if not posts:
        raise HTTPException(409, "Ce livrable ne contient pas de post à publier")
    quand = entree.quand or datetime.now(timezone.utc)
    if quand.tzinfo is None:
        quand = quand.replace(tzinfo=timezone.utc)
    if quand < datetime.now(timezone.utc) - timedelta(minutes=1):
        raise HTTPException(422, "La date de publication est déjà passée")
    media = None
    if entree.media_id:
        media = await session.get(Media, entree.media_id)
        if media is None or media.job_id != job.id:
            raise HTTPException(404, "Image introuvable sur cette mission")
        # LinkedIn publie ici du texte seul : il n'a pas besoin de lire l'image.
        if set(entree.reseaux) - {"linkedin"} and not medias.peut_partager():
            raise HTTPException(409, "La publication d'images n'est pas encore activée sur cette installation de Simplmarket.")
    if "instagram" in entree.reseaux and not (entree.image_url or media):
        raise HTTPException(422, "Instagram demande une image : ajoutez une photo")
    if "tiktok" in entree.reseaux and not (entree.image_url or media):
        raise HTTPException(422, "TikTok demande une vidéo ou une photo : ajoutez un fichier")
    for reseau in entree.reseaux:
        try:
            c = await diffusion.connexion(session, diffusion.COMPTE_DU_RESEAU[reseau])
        except reseaux.ErreurReseau as e:
            raise HTTPException(409, str(e)) from e
        if not diffusion.pret_a_publier(c, reseau):
            raise HTTPException(409, f"Choisissez le compte {diffusion.NOMS_RESEAUX[reseau]} à utiliser (onglet Connecteurs)")
    return await _programmer(job, posts, entree.reseaux, quand, entree.image_url, media, request, session)


async def _programmer(job: Job, posts, choisis, quand: datetime, image_url: str | None, media, request: Request,
                      session) -> list[Publication]:
    """Crée les publications (un post par réseau) et les met en file pour l'heure prévue."""
    entree = SimpleNamespace(reseaux=choisis, image_url=image_url)
    creees = []
    for reseau in entree.reseaux:
        # Le post écrit pour ce réseau, sinon le premier post du livrable.
        post = next((p for p in posts if p.plateforme == reseau), posts[0])
        texte = "\n\n".join(filter(None, [post.texte, " ".join(f"#{h}" for h in post.hashtags)]))
        if media:
            image = "" if reseau == "linkedin" else f"{medias.PREFIXE}{media.id}"
        else:
            image = entree.image_url or ""
        publication = Publication(job_id=job.id, plateforme=reseau, texte=texte, image_url=image, programmee_le=quand)
        session.add(publication)
        creees.append(publication)
    if media and set(entree.reseaux) - {"linkedin"}:
        medias.partager(media, quand)
    await session.commit()
    for publication in creees:
        await request.app.state.file.enqueue_job(
            "publier", str(publication.id), _job_id=f"publication-{publication.id}", _defer_until=quand,
        )
    return creees


class PublicationAuto(BaseModel):
    actif: bool = False
    reseaux: list[Reseau] = []


@app.get("/marque/publication-auto", response_model=PublicationAuto)
async def lire_publication_auto(session=Depends(session_db)):
    return PublicationAuto.model_validate((await _marque(session)).publication_auto or {})


@app.put("/marque/publication-auto", response_model=PublicationAuto)
async def regler_publication_auto(entree: PublicationAuto, session=Depends(session_db)):
    """Autorise (ou non) l'expert Réseaux sociaux à publier dès que le client approuve un livrable."""
    marque = await _marque(session)
    marque.publication_auto = entree.model_dump()
    await session.merge(marque)
    await session.commit()
    return entree


async def _publier_a_l_approbation(job: Job, request: Request, session) -> tuple[list, str | None]:
    """Publication automatique : chaque réseau autorisé et prêt reçoit son post ; les autres sont expliqués.

    L'approbation est déjà enregistrée : un réseau en erreur n'annule jamais la validation du client.
    """
    reglage = PublicationAuto.model_validate((await _marque(session)).publication_auto or {})
    if not reglage.actif or not reglage.reseaux:
        return [], None
    apercu = await apercu_job(job.id, session)
    posts = [p for p in apercu.publications if p.type == "social"]
    fiches = [i for i, p in enumerate(apercu.publications) if p.type == "page_facebook" and not p.appliquee_le]
    note_page = ""
    if fiches and "facebook" in reglage.reseaux:
        try:
            for i in fiches:
                await _appliquer_fiche(job, i, session)
            note_page = " Page Facebook mise à jour."
        except HTTPException as e:
            note_page = f" Page Facebook non modifiée : {e.detail}"
    if not posts:
        return [], (note_page.strip() if note_page else
                    "Publication automatique : ce livrable ne contient pas de post à publier.")
    media = await session.scalar(select(Media).where(Media.job_id == job.id).order_by(Media.cree_le).limit(1))
    image_possible = media is not None and medias.peut_partager()
    prets, ignores = [], []
    for reseau in reglage.reseaux:
        nom = diffusion.NOMS_RESEAUX[reseau]
        try:
            c = await diffusion.connexion(session, diffusion.COMPTE_DU_RESEAU[reseau])
        except reseaux.ErreurReseau:
            ignores.append(f"{nom} (compte non connecté)")
            continue
        if not diffusion.pret_a_publier(c, reseau):
            ignores.append(f"{nom} (compte à choisir dans Connecteurs)")
        elif reseau in ("instagram", "tiktok") and not image_possible:
            ignores.append(f"{nom} (une photo jointe à la mission est nécessaire)")
        else:
            prets.append(reseau)
    creees = []
    if prets:
        creees = await _programmer(job, posts, prets, datetime.now(timezone.utc), None,
                                   media if image_possible else None, request, session)
    message = (f"Publication automatique : {', '.join(diffusion.NOMS_RESEAUX[r] for r in prets)} en cours."
               if prets else "Publication automatique : aucun réseau n'était prêt.")
    if ignores:
        message += f" Non publié sur : {', '.join(ignores)}."
    return creees, message + note_page


@app.get("/publications", response_model=list[PublicationSortie])
async def lister_publications(job_id: uuid.UUID | None = None, session=Depends(session_db)):
    requete = select(Publication).order_by(Publication.programmee_le.desc()).limit(100)
    if job_id:
        requete = requete.where(Publication.job_id == job_id)
    return (await session.scalars(requete)).all()


class HistoriquePublications(BaseModel):
    elements: list[PublicationSortie]
    compteurs: dict[str, int]
    suite: bool


@app.get("/publications/historique", response_model=HistoriquePublications)
async def historique_publications(
    statut: Literal["programmee", "publiee", "echec", "annulee"] | None = None,
    plateforme: Reseau | None = None,
    page: int = Query(0, ge=0, le=10_000),
    session=Depends(session_db),
):
    """Tout ce qui a été publié, programmé, refusé ou annulé, du plus récent au plus ancien."""
    par_page = 20
    # Un brouillon déposé dans l'appli TikTok compte comme publié.
    groupe = case((Publication.statut == "envoyee", "publiee"), else_=Publication.statut)
    filtre = [Publication.plateforme == plateforme] if plateforme else []
    compteurs = dict.fromkeys(("programmee", "publiee", "echec", "annulee"), 0)
    for s, n in (await session.execute(select(groupe, func.count()).where(*filtre).group_by(groupe))).all():
        compteurs[s] = n
    if statut:
        filtre.append(groupe == statut)
    lignes = (await session.scalars(
        select(Publication).where(*filtre)
        .order_by(func.coalesce(Publication.publiee_le, Publication.programmee_le).desc(), Publication.id)
        .offset(page * par_page).limit(par_page + 1)
    )).all()
    return HistoriquePublications(
        elements=[PublicationSortie.model_validate(p) for p in lignes[:par_page]],
        compteurs=compteurs, suite=len(lignes) > par_page,
    )


class MediaSortie(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    job_id: uuid.UUID | None
    nom: str
    largeur: int
    hauteur: int


@app.post("/medias", response_model=MediaSortie, status_code=201)
async def envoyer_media(request: Request, nom: str = Query("image", max_length=200), session=Depends(session_db)):
    """Reçoit le fichier brut dans le corps de la requête, en s'arrêtant dès qu'il dépasse la limite."""
    octets = bytearray()
    async for morceau in request.stream():
        octets += morceau
        if len(octets) > medias.TAILLE_MAX:
            raise HTTPException(413, "Image trop lourde : 10 Mo au maximum.")
    if not octets:
        raise HTTPException(422, "Fichier vide")
    try:
        return await medias.enregistrer(session, bytes(octets), nom)
    except medias.ImageRefusee as e:
        raise HTTPException(422, str(e)) from e
    except OSError as e:
        raise HTTPException(503, "L'image n'a pas pu être enregistrée. Réessayez dans un instant.") from e


def _reponse_image(octets: bytes, cache: str) -> Response:
    return Response(octets, media_type="image/jpeg",
                    headers={"Cache-Control": cache, "X-Content-Type-Options": "nosniff"})


@app.get("/medias/public/{jeton}.jpg")
async def lire_media_public(jeton: str, request: Request):
    """Adresse lue par Facebook, Instagram et TikTok, ouverte seulement autour de la date de publication."""
    async with request.app.state.sessions(info={"systeme": True}) as session:
        media = await session.scalar(select(Media).where(Media.jeton == jeton))
    if media is None or not media.partage_jusquau or media.partage_jusquau < datetime.now(timezone.utc):
        raise HTTPException(404, "Image introuvable")
    try:
        return _reponse_image(await stockage().lire(media.cle), "no-store")
    except OSError as e:
        raise HTTPException(404, "Image introuvable") from e


@app.get("/medias/{media_id}/fichier")
async def lire_media(media_id: uuid.UUID, session=Depends(session_db)):
    media = await session.get(Media, media_id)
    if media is None:
        raise HTTPException(404, "Image introuvable")
    try:
        return _reponse_image(await stockage().lire(media.cle), "private, max-age=86400")
    except OSError as e:
        raise HTTPException(404, "Image introuvable") from e


@app.delete("/medias/{media_id}", status_code=204)
async def retirer_media(media_id: uuid.UUID, session=Depends(session_db)):
    """Retire une image pas encore envoyée avec une demande."""
    media = await session.get(Media, media_id)
    if media is None:
        raise HTTPException(404, "Image introuvable")
    if media.job_id is not None:
        raise HTTPException(409, "Cette image est déjà jointe à une mission")
    await medias.supprimer(session, [media])


@app.get("/jobs/{job_id}/medias", response_model=list[MediaSortie])
async def medias_du_job(job_id: uuid.UUID, session=Depends(session_db)):
    return (await session.scalars(select(Media).where(Media.job_id == job_id).order_by(Media.cree_le))).all()


@app.delete("/publications/{publication_id}", response_model=PublicationSortie)
async def annuler_publication(publication_id: uuid.UUID, session=Depends(session_db)):
    publication = await session.get(Publication, publication_id)
    if publication is None:
        raise HTTPException(404, "Publication introuvable")
    if publication.statut != "programmee":
        raise HTTPException(409, "Seule une publication programmée peut être annulée")
    publication.statut = "annulee"
    await session.commit()
    return publication


class CampagneReseauEntree(BaseModel):
    plateforme: PlateformeReseau


@app.post("/jobs/{job_id}/campagne-reseau", response_model=CampagneSortie, status_code=201)
async def creer_campagne_reseau(job_id: uuid.UUID, entree: CampagneReseauEntree, session=Depends(session_db)):
    """Crée sur Meta Ads (en pause) ou LinkedIn Ads (en brouillon) la campagne d'un plan approuvé."""
    job = await session.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "Tâche introuvable")
    if job.agent != "ads" or job.statut != "termine" or not job.resultat:
        raise HTTPException(409, "Seul un livrable terminé de l'agent Publicité peut devenir une campagne")
    if not job.approuve:
        raise HTTPException(409, "Approuvez d'abord le livrable")
    marque = await _marque(session)
    appels: list = []
    try:
        c = await diffusion.connexion(session, entree.plateforme)
        if not c.donnees.get("ad_account"):
            raise reseaux.ErreurReseau("Choisissez le compte publicitaire à utiliser (onglet Connecteurs).")
        if entree.plateforme == "meta" and not c.donnees.get("page_id"):
            raise reseaux.ErreurReseau("Choisissez la Page Facebook qui diffusera la publicité (onglet Connecteurs).")
        with collecte() as appels:
            plan = google.valider_plan(await extraire_plan_ads(job.demande, job.resultat, marque.site))
        ressource = await (
            reseaux.meta_creer_campagne(c.donnees, c.jeton, plan, marque.nom or "Annonceur")
            if entree.plateforme == "meta"
            else reseaux.linkedin_creer_campagne(c.donnees, c.jeton, plan)
        )
    except (reseaux.ErreurReseau, google.ErreurGoogle, ErreurDefinitive, ErreurTemporaire) as e:
        await enregistrer_consommation(session, appels, f"{entree.plateforme} Ads", job.id)
        await session.commit()
        raise _erreur_reseau(e) from e
    await enregistrer_consommation(session, appels, f"{entree.plateforme} Ads", job.id)
    campagne = CampagneAds(job_id=job.id, plateforme=entree.plateforme, nom=plan["nom"], ressource=ressource, plan=plan)
    session.add(campagne)
    await session.commit()
    return CampagneSortie.model_validate(campagne, from_attributes=True)


class CampagneTousSortie(CampagneSortie):
    plateforme: str
    lien: str = ""
    # Campagnes e-mail : ouvertures uniques.
    ouvertures: int | None = None


@app.get("/campagnes", response_model=list[CampagneTousSortie])
async def lister_toutes_campagnes(session=Depends(session_db)):
    """Toutes les campagnes créées (Google, Meta, LinkedIn), avec leurs résultats quand la régie les donne."""
    campagnes = (await session.scalars(select(CampagneAds).order_by(CampagneAds.cree_le.desc()))).all()
    google_resultats = {c.ressource: c for c in await lister_campagnes(session)}
    sorties = []
    for c in campagnes:
        sortie = CampagneTousSortie.model_validate(c, from_attributes=True)
        if c.plateforme == "google":
            base = google_resultats.get(c.ressource)
            if base:
                sortie = CampagneTousSortie(**base.model_dump(), plateforme="google",
                                            lien=f"https://ads.google.com/aw/campaigns?campaignId={c.ressource.rsplit('/', 1)[-1]}")
        elif c.plateforme == "brevo":
            conn = await session.get(ConnexionReseau, cle_espace(session, plateforme="brevo"))
            if conn:
                try:
                    stats = await brevo.statistiques(conn.jeton, c.ressource)
                    sortie.statut, sortie.impressions, sortie.clics = stats["statut"], stats["impressions"], stats["clics"]
                    sortie.ouvertures = stats["ouvertures"]
                except brevo.ErreurBrevo:
                    pass
        else:
            conn = await session.get(ConnexionReseau, cle_espace(session, plateforme=c.plateforme))
            if conn:
                sortie.lien = reseaux.lien_campagne(c.plateforme, c.ressource, conn.donnees)
                if c.plateforme == "meta":
                    try:
                        for cle, valeur in (await reseaux.meta_metriques(conn.jeton, c.ressource)).items():
                            setattr(sortie, cle, valeur)
                    except reseaux.ErreurReseau:
                        pass
                else:
                    sortie.statut = "DRAFT"
        sorties.append(sortie)
    return sorties


class StatsReseauxSortie(BaseModel):
    plateformes: list[dict]
    erreurs: list[str]


@app.get("/reseaux/statistiques", response_model=StatsReseauxSortie)
async def statistiques_reseaux(session=Depends(session_db)):
    return await diffusion.statistiques(session)


class ElementBoite(BaseModel):
    # Identifiant de la ligne dans la boîte (None pour les exemples de la démo).
    cle: str | None
    statut: str
    plateforme: str
    type: str
    id: str
    auteur: str
    texte: str
    date: str | None
    contexte: str
    lien: str | None
    exemple: bool


StatutBoite = Literal["a_traiter", "traite", "ignore"]


class BoiteSortie(BaseModel):
    elements: list[ElementBoite]
    erreurs: list[str]
    exemples: bool
    compteurs: dict[str, int]
    # Il reste des éléments après cette page.
    suite: bool
    # Quota du jour atteint : les nouveaux messages ne sont plus enregistrés jusqu'à demain.
    quota_atteint: bool


@app.get("/boite", response_model=BoiteSortie)
async def lire_boite(request: Request, statut: StatutBoite = "a_traiter", plateforme: Reseau | None = None,
                     page: int = Query(0, ge=0, le=10_000), session=Depends(session_db)):
    """Commentaires et messages de Facebook, Instagram et LinkedIn, gardés en base, par statut et par page."""
    return await boite.lire(session, request.app.state.file, statut, plateforme, page, par_page=30,
                            demo=settings().generateur == "simule")


@app.post("/boite/actualiser", status_code=204)
async def actualiser_boite(request: Request, session=Depends(session_db)):
    """Relève tout de suite les réseaux du client (au plus une fois par minute)."""
    await boite.releve_manuelle(session, request.app.state.file)


class StatutEntree(BaseModel):
    cles: list[uuid.UUID] = Field(min_length=1, max_length=500)
    statut: StatutBoite


@app.post("/boite/statut")
async def statut_boite(entree: StatutEntree, session=Depends(session_db)):
    """Marque des éléments comme traités, ignorés, ou de nouveau à traiter."""
    return {"modifies": await boite.changer_statut(session, entree.cles, entree.statut)}


@app.get("/reseaux/meta/webhook", response_class=PlainTextResponse)
async def verifier_webhook_meta(request: Request):
    """Vérification de l'abonnement par Meta : on renvoie le défi si le jeton est le bon."""
    p = request.query_params
    jeton = settings().meta_webhook_jeton
    if not jeton or p.get("hub.mode") != "subscribe" or not secrets.compare_digest(p.get("hub.verify_token", ""), jeton):
        raise HTTPException(403, "Jeton de vérification invalide")
    return p.get("hub.challenge", "")


@app.post("/reseaux/meta/webhook", status_code=200)
async def webhook_meta(request: Request):
    """Commentaires et messages reçus en direct, signés par Meta avec le secret de l'appli."""
    corps = await request.body()
    if not boite.signature_valide(settings().meta_app_secret, corps, request.headers.get("x-hub-signature-256")):
        raise HTTPException(401, "Signature invalide")
    try:
        donnees = json.loads(corps)
    except ValueError:
        raise HTTPException(400, "Contenu illisible")
    await boite.recevoir_webhook_meta(request.app.state.sessions, donnees)
    return {"ok": True}


class ReponseEntree(BaseModel):
    plateforme: Reseau
    type: Literal["commentaire", "message"]
    id: str = Field(min_length=1, max_length=300)
    texte: str = Field(min_length=1, max_length=2000)


@app.post("/boite/repondre", status_code=204)
async def repondre_boite(entree: ReponseEntree, session=Depends(session_db)):
    try:
        await diffusion.repondre(session, entree.plateforme, entree.type, entree.id, entree.texte)
    except reseaux.ErreurReseau as e:
        raise _erreur_reseau(e) from e
    # Répondu : l'élément quitte la liste « à traiter ».
    await boite.marquer_repondu(session, entree.plateforme, entree.type, entree.id)


class SuggestionEntree(BaseModel):
    plateforme: Reseau
    texte: str = Field(min_length=1, max_length=4000)


@app.post("/boite/suggestion")
async def suggerer_reponse(entree: SuggestionEntree, session=Depends(session_db)):
    """Réponse proposée par l'agent Réseaux sociaux, à relire avant envoi."""
    titulaire = (await lire_affectations(session)).get("social", "claude")
    appels: list = []
    try:
        with collecte() as appels:
            texte = await proposer_reponse(entree.texte, entree.plateforme, (await _marque(session)).en_texte(), titulaire)
    except (ErreurDefinitive, ErreurTemporaire) as e:
        raise HTTPException(502, "La réponse n'a pas pu être proposée. Réessayez dans un instant.") from e
    finally:
        await enregistrer_consommation(session, appels, "boîte de réception")
        await session.commit()
    return {"texte": texte}


# --- Historique : les actions prises dans le temps (frise du tableau de bord) ---------------------


class Evenement(BaseModel):
    date: datetime
    # mission_confiee, livrable_pret, livrable_approuve, mission_echec, publication_programmee,
    # publication_publiee, publication_envoyee, publication_echec, campagne_creee, compte_connecte
    type: str
    agent: str | None = None
    plateforme: str | None = None
    texte: str = ""
    echeance: datetime | None = None
    erreur: str | None = None
    conversation_id: uuid.UUID | None = None
    lien: str | None = None


@app.get("/historique", response_model=list[Evenement])
async def historique(jours: int = 30, session=Depends(session_db)):
    """Ce que l'équipe et le client ont fait sur la période, du plus récent au plus ancien."""
    debut = datetime.now(timezone.utc) - timedelta(days=max(1, min(jours, 365)))
    evenements: list[Evenement] = []

    jobs = await session.scalars(select(Job).where(Job.origine == "chat", Job.maj_le >= debut))
    for j in jobs:
        commun = dict(agent=j.agent, texte=j.demande[:200], conversation_id=j.conversation_id)
        if j.cree_le >= debut:
            evenements.append(Evenement(date=j.cree_le, type="mission_confiee", **commun))
        if j.statut == "termine":
            evenements.append(Evenement(date=j.maj_le, type="livrable_approuve" if j.approuve else "livrable_pret", **commun))
        elif j.statut == "echec":
            evenements.append(Evenement(date=j.maj_le, type="mission_echec", erreur=j.erreur, **commun))

    for p in await session.scalars(select(Publication).where(Publication.cree_le >= debut)):
        commun = dict(plateforme=p.plateforme, texte=p.texte[:200], echeance=p.programmee_le)
        if p.programmee_le - p.cree_le > timedelta(minutes=2):
            evenements.append(Evenement(date=p.cree_le, type="publication_programmee", **commun))
        if p.statut in ("publiee", "envoyee"):
            evenements.append(Evenement(date=p.publiee_le or p.programmee_le, type=f"publication_{p.statut}",
                                        lien=p.lien or None, **commun))
        elif p.statut == "echec":
            evenements.append(Evenement(date=p.programmee_le, type="publication_echec", erreur=p.erreur, **commun))

    for c in await session.scalars(select(CampagneAds).where(CampagneAds.cree_le >= debut)):
        evenements.append(Evenement(date=c.cree_le, type="campagne_creee", plateforme=c.plateforme, texte=c.nom))

    for c in await session.scalars(select(ConnexionReseau).where(ConnexionReseau.maj_le >= debut)):
        evenements.append(Evenement(date=c.maj_le, type="compte_connecte", plateforme=c.plateforme, texte=c.compte))
    google_connecte = await session.get(ConnexionGoogle, cle_espace(session))
    if google_connecte and google_connecte.maj_le >= debut:
        evenements.append(Evenement(date=google_connecte.maj_le, type="compte_connecte", plateforme="google",
                                    texte=google_connecte.email))

    return sorted(evenements, key=lambda e: e.date, reverse=True)[:500]


# ---------------------------------------------------------------------------
# Crédits par modèle : solde, recharges Stripe, revenus de l'agence
# ---------------------------------------------------------------------------

class RechargeSortie(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    fournisseur: str
    montant_eur: float
    statut: str
    cree_le: datetime
    payee_le: datetime | None


class CreditModele(BaseModel):
    fournisseur: str
    nom: str
    modele: str
    disponible: bool
    solde_eur: float
    reference_eur: float
    pourcentage: int | None  # None : jamais rechargé
    conso_30j_eur: float
    jours_restants: int | None
    alerte: bool


class CreditsSortie(BaseModel):
    facturation_active: bool
    mode_test: bool
    marge: float
    packs: list[int]
    montant_min: int
    montant_max: int
    modeles: list[CreditModele]
    recharges: list[RechargeSortie]
    revenus_recharges_eur: float
    marge_gagnee_eur: float


@app.get("/credits", response_model=CreditsSortie)
async def lire_credits(session=Depends(session_db)):
    r = settings()
    depuis = datetime.now(timezone.utc) - timedelta(days=30)
    soldes = {c.fournisseur: c for c in await session.scalars(select(Credit))}
    conso = dict((await session.execute(
        select(Consommation.fournisseur, func.coalesce(func.sum(Consommation.facture_eur), 0))
        .where(Consommation.cree_le >= depuis).group_by(Consommation.fournisseur)
    )).all())
    modeles = []
    for cle, nom in FOURNISSEURS.items():
        c = soldes.get(cle)
        solde, reference = (c.solde_eur, c.reference_eur) if c else (0.0, 0.0)
        pourcentage = max(0, min(100, round(100 * solde / reference))) if reference > 0 else None
        par_jour = float(conso.get(cle, 0)) / 30
        modeles.append(CreditModele(
            fournisseur=cle, nom=nom, modele=modele_de(cle), disponible=disponible(cle),
            solde_eur=round(solde, 4), reference_eur=reference, pourcentage=pourcentage,
            conso_30j_eur=round(float(conso.get(cle, 0)), 4),
            jours_restants=int(max(solde, 0) / par_jour) if par_jour > 0 else None,
            alerte=pourcentage is not None and pourcentage < credits.SEUIL_ALERTE * 100,
        ))
    recharges = (await session.scalars(
        select(Recharge).where(Recharge.statut == "payee").order_by(Recharge.payee_le.desc()).limit(20))).all()
    revenus = await session.scalar(
        select(func.coalesce(func.sum(Recharge.montant_eur), 0)).where(Recharge.statut == "payee"))
    # Marge : ce qui a été décompté aux clients moins le prix public des modèles (converti en euros).
    marge = await session.scalar(select(func.coalesce(
        func.sum(Consommation.facture_eur - Consommation.cout_usd * r.taux_usd_eur), 0
    )).where(Consommation.facture_eur.is_not(None)))
    return CreditsSortie(
        facturation_active=credits.facturation_active(), mode_test=credits.mode_test(), marge=r.marge_credits,
        packs=credits.packs(), montant_min=credits.MONTANT_MIN, montant_max=credits.MONTANT_MAX,
        modeles=modeles, recharges=recharges,
        revenus_recharges_eur=round(float(revenus), 2), marge_gagnee_eur=round(float(marge), 2),
    )


class RechargeEntree(BaseModel):
    fournisseur: Literal["claude", "deepseek", "gemini", "openai"]
    montant: float = Field(ge=credits.MONTANT_MIN, le=credits.MONTANT_MAX)


@app.post("/credits/recharger")
async def recharger(entree: RechargeEntree, session=Depends(session_db)):
    try:
        url = await credits.creer_paiement(session, entree.fournisseur, FOURNISSEURS[entree.fournisseur], entree.montant)
    except credits.ErreurPaiement as e:
        raise HTTPException(409, str(e))
    return {"url": url}


@app.get("/credits/verifier", response_model=RechargeSortie | None)
async def verifier_recharge(session_id: str, session=Depends(session_db)):
    """Au retour de Stripe : confirme le paiement tout de suite, sans attendre le webhook."""
    if not credits.facturation_active():
        raise HTTPException(409, "Les recharges ne sont pas activées.")
    try:
        return await credits.verifier_session(session, session_id)
    except credits.ErreurPaiement as e:
        raise HTTPException(502, str(e))


@app.post("/stripe/webhook")
async def webhook_stripe(request: Request, session=Depends(session_db)):
    # Pas de client connecté : chaque événement retrouve son espace par la recharge, la facture ou le client Stripe.
    session.info["systeme"] = True
    secret = settings().stripe_webhook_secret
    corps = await request.body()
    if not secret or not credits.verifier_signature(corps, request.headers.get("stripe-signature", ""), secret):
        raise HTTPException(400, "Signature invalide")
    evenement = json.loads(corps)
    objet = evenement.get("data", {}).get("object", {})
    if evenement.get("type") in ("checkout.session.completed", "checkout.session.async_payment_succeeded") \
            and objet.get("payment_status") == "paid" and (objet.get("metadata") or {}).get("recharge_id"):
        await credits.crediter(session, uuid.UUID(objet["metadata"]["recharge_id"]), objet["id"])
    try:
        await facturation.evenement_stripe(session, evenement)
    except credits.ErreurPaiement:
        # Stripe renverra l'événement : on lui répond en erreur pour qu'il réessaie.
        raise HTTPException(502, "Stripe injoignable")
    return {"recu": True}


# ---------------------------------------------------------------------------
# Facturation après usage : vue d'ensemble, moyens de paiement, factures, alertes de budget
# ---------------------------------------------------------------------------

class CompteSortie(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    raison_sociale: str = ""
    email: str = ""
    adresse: str = ""
    code_postal: str = ""
    ville: str = ""
    pays: str = "FR"
    tva_intracom: str = ""


class CompteEntree(BaseModel):
    raison_sociale: str = Field("", max_length=200)
    email: str = Field("", max_length=200, pattern=r"^$|^[^@\s]+@[^@\s]+\.[^@\s]+$")
    adresse: str = Field("", max_length=300)
    code_postal: str = Field("", max_length=20)
    ville: str = Field("", max_length=100)
    pays: str = Field("FR", pattern=r"^[A-Z]{2}$")
    tva_intracom: str = Field("", max_length=30)


class LigneFacture(BaseModel):
    fournisseur: str
    nom: str
    montant_ht: float
    appels: int


class Mois(BaseModel):
    periode: str
    total_eur: float
    credit_eur: float
    facture_eur: float
    projection_eur: float
    jours_ecoules: int
    jours_mois: int
    par_modele: dict[str, float]
    par_service: dict[str, float]
    lignes_facture: list[LigneFacture]


class AlerteSortie(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    seuil_eur: float
    par_email: bool
    declenchee_ce_mois: bool = False
    declenchee_le: datetime | None


class DocumentFacture(BaseModel):
    id: uuid.UUID
    type: Literal["mensuelle", "recharge"]
    numero: str
    libelle: str
    date: datetime
    montant_ttc: float
    statut: str
    lien: str
    pdf: str
    erreur: str | None = None


class FacturationSortie(BaseModel):
    active: bool
    mode_test: bool
    tva: float
    email_possible: bool
    a_un_moyen: bool
    compte: CompteSortie
    mois: Mois
    alertes: list[AlerteSortie]
    factures: list[DocumentFacture]


@app.get("/facturation", response_model=FacturationSortie)
async def lire_facturation(session=Depends(session_db)):
    r = settings()
    maintenant = datetime.now(timezone.utc)
    periode = facturation.periode_de(maintenant)
    compte = await session.get(facturation.CompteFacturation, cle_espace(session))
    alertes = [
        AlerteSortie.model_validate(a).model_copy(update={"declenchee_ce_mois": a.periode_declenchee == periode})
        for a in await session.scalars(select(AlerteBudget).order_by(AlerteBudget.seuil_eur))
    ]
    documents = [
        DocumentFacture(id=f.id, type="mensuelle", numero=f.numero, libelle=f"Consommation {f.periode[5:]}/{f.periode[:4]}",
                        date=f.cree_le, montant_ttc=f.montant_ttc, statut=f.statut, lien=f.lien, pdf=f.pdf, erreur=f.erreur)
        for f in await session.scalars(select(Facture).order_by(Facture.cree_le.desc()).limit(36))
    ] + [
        DocumentFacture(id=rc.id, type="recharge", numero="", libelle=f"Recharge {FOURNISSEURS.get(rc.fournisseur, rc.fournisseur)}",
                        date=rc.payee_le or rc.cree_le, montant_ttc=rc.montant_eur, statut="payee", lien="",
                        pdf=rc.facture_pdf or "")
        for rc in await session.scalars(select(Recharge).where(Recharge.statut == "payee").order_by(Recharge.payee_le.desc()).limit(36))
    ]
    return FacturationSortie(
        active=credits.facturation_active(), mode_test=credits.mode_test(), tva=r.tva,
        email_possible=bool(r.smtp_hote), a_un_moyen=bool(compte and compte.moyen_defaut),
        compte=CompteSortie.model_validate(compte) if compte else CompteSortie(),
        mois=Mois(**await facturation.consommation_du_mois(session, periode)),
        alertes=alertes, factures=sorted(documents, key=lambda d: d.date, reverse=True),
    )


@app.put("/facturation/compte", response_model=CompteSortie)
async def enregistrer_compte(entree: CompteEntree, session=Depends(session_db)):
    try:
        return await facturation.enregistrer_compte(session, entree.model_dump())
    except credits.ErreurPaiement as e:
        raise HTTPException(502, str(e))


class MoyenSortie(BaseModel):
    id: str
    type: Literal["carte", "sepa"]
    libelle: str
    derniers: str
    expiration: str | None
    expiree: bool = False
    pays: str = ""
    defaut: bool


@app.get("/facturation/moyens", response_model=list[MoyenSortie])
async def lister_moyens(session=Depends(session_db)):
    try:
        return await facturation.moyens(session)
    except credits.ErreurPaiement as e:
        raise HTTPException(502, str(e))


@app.post("/facturation/moyens")
async def ajouter_moyen(type: Literal["carte", "sepa"] | None = None, session=Depends(session_db)):
    try:
        return {"url": await facturation.page_ajout_moyen(session, type)}
    except credits.ErreurPaiement as e:
        raise HTTPException(409, str(e))


@app.get("/facturation/moyens/confirmer")
async def confirmer_moyen(session_id: str, session=Depends(session_db)):
    if not credits.facturation_active():
        raise HTTPException(409, "La facturation n'est pas activée.")
    try:
        return {"enregistre": bool(await facturation.confirmer_moyen(session, session_id))}
    except credits.ErreurPaiement as e:
        raise HTTPException(502, str(e))


async def _moyen_du_compte(session, moyen: str) -> None:
    if moyen not in {m["id"] for m in await facturation.moyens(session)}:
        raise HTTPException(404, "Moyen de paiement introuvable")


@app.put("/facturation/moyens/{moyen}/defaut", status_code=204)
async def moyen_par_defaut(moyen: str, session=Depends(session_db)):
    try:
        await _moyen_du_compte(session, moyen)
        await facturation.definir_defaut(session, moyen)
    except credits.ErreurPaiement as e:
        raise HTTPException(502, str(e))


@app.delete("/facturation/moyens/{moyen}", status_code=204)
async def retirer_moyen(moyen: str, session=Depends(session_db)):
    try:
        await _moyen_du_compte(session, moyen)
        await facturation.retirer(session, moyen)
    except credits.ErreurPaiement as e:
        raise HTTPException(502, str(e))


class AlerteEntree(BaseModel):
    seuil_eur: float = Field(gt=0, le=100_000)
    par_email: bool = False


@app.post("/facturation/alertes", response_model=AlerteSortie, status_code=201)
async def ajouter_alerte(entree: AlerteEntree, session=Depends(session_db)):
    alerte = AlerteBudget(seuil_eur=round(entree.seuil_eur, 2), par_email=entree.par_email)
    session.add(alerte)
    await session.commit()
    # Un seuil déjà dépassé ce mois-ci se déclenche tout de suite.
    await facturation.verifier_alertes(session)
    await session.refresh(alerte)
    periode = facturation.periode_de(datetime.now(timezone.utc))
    return AlerteSortie.model_validate(alerte).model_copy(update={"declenchee_ce_mois": alerte.periode_declenchee == periode})


@app.delete("/facturation/alertes/{alerte_id}", status_code=204)
async def supprimer_alerte(alerte_id: uuid.UUID, session=Depends(session_db)):
    await session.execute(delete(AlerteBudget).where(AlerteBudget.id == alerte_id))
    await session.commit()



# --- Propositions de la semaine ----------------------------------------------------------------------


class BudgetPub(BaseModel):
    enveloppe: float
    reserve: float
    disponible: float


class EnveloppeEntree(BaseModel):
    enveloppe: float = Field(ge=0, le=1_000_000)


@app.get("/budget-pub", response_model=BudgetPub)
async def lire_budget_pub(session=Depends(session_db)):
    """Enveloppe publicitaire du mois, part réservée par les propositions approuvées, et solde disponible."""
    return await propositions.solde(session)


@app.put("/budget-pub", response_model=BudgetPub)
async def regler_budget_pub(entree: EnveloppeEntree, session=Depends(session_db)):
    marque = await _marque(session)
    marque.budget_pub_mensuel_eur = round(entree.enveloppe, 2)
    await session.merge(marque)
    await session.commit()
    return await propositions.solde(session)


class PropositionSortie(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    expert: str
    titre: str
    description: str
    priorite: int
    type: str
    contenu: PublicationApercu
    budget_propose: float | None
    duree_proposee: int | None
    statut: str
    semaine: date
    budget_reserve: float
    media_id: uuid.UUID | None = None
    job_id: uuid.UUID | None
    resultat: str | None
    # Régie (meta, google, linkedin) et personnes touchées estimées (basse, haute), pour une dépense.
    regie: str | None = None
    portee: tuple[int, int] | None = None
    # Conversation de la mission créée à l'approbation (ouverte depuis la fiche de l'expert).
    conversation_id: uuid.UUID | None = None
    # Campagne approuvée : où l'activer et la régler chez la régie.
    liens: list[dict[str, str]] = []


async def _sortie_proposition(session, p: Proposition) -> PropositionSortie:
    sortie = PropositionSortie.model_validate(p)
    if p.budget_propose:
        sortie.regie = propositions.regie(p)
        sortie.portee = propositions.portee(p.budget_propose, p.duree_proposee or 1, sortie.regie)
    if p.job_id:
        job = await session.get(Job, p.job_id)
        sortie.conversation_id = job.conversation_id if job else None
    if p.type == "campagne_sponsorisee" and p.statut in ("approuvee", "appliquee"):
        sortie.liens = await _liens_regie(session, p)
    return sortie


async def _liens_regie(session, p: Proposition) -> list[dict[str, str]]:
    """Après approbation : la campagne chez la régie, et la page où régler les publicités."""
    regie = propositions.regie(p)
    nom = {"meta": "Meta", "google": "Google Ads", "linkedin": "LinkedIn"}.get(regie, regie)
    connexion = await session.get(ConnexionReseau, cle_espace(session, plateforme=regie))
    donnees = connexion.donnees if connexion else {}
    liens = []
    campagne = await session.scalar(select(CampagneAds).where(CampagneAds.job_id == p.job_id)) if p.job_id else None
    if campagne:
        liens.append({"libelle": f"Activer la campagne sur {nom}",
                      "url": reseaux.lien_campagne(campagne.plateforme, campagne.ressource, donnees)})
    elif regie == "meta":
        compte = re.sub(r"^act_", "", donnees.get("ad_account", ""))
        liens.append({"libelle": "Créer la campagne sur Meta",
                      "url": f"https://adsmanager.facebook.com/adsmanager/manage/campaigns{'?act=' + compte if compte else ''}"})
    elif regie == "google":
        liens.append({"libelle": "Créer la campagne sur Google Ads", "url": "https://ads.google.com/aw/campaigns"})
    paiement = reseaux.lien_paiement(regie, donnees)
    if paiement:
        liens.append({"libelle": f"Régler sur {nom}", "url": paiement})
    return [l for l in liens if l["url"]]


@app.get("/propositions", response_model=list[PropositionSortie])
async def lister_propositions(request: Request, semaine: str = "courante", session=Depends(session_db)):
    """Les propositions de la semaine, de la plus prioritaire à la moins prioritaire.

    À la première visite d'une semaine sans propositions, leur préparation est lancée (une seule fois).
    """
    try:
        lundi = propositions.lundi() if semaine == "courante" else propositions.lundi(date.fromisoformat(semaine))
    except ValueError as e:
        raise HTTPException(422, "Semaine invalide : « courante » ou une date AAAA-MM-JJ") from e
    liste = (await session.scalars(
        select(Proposition).where(Proposition.semaine == lundi)
        .order_by(Proposition.priorite, Proposition.created_at)
    )).all()
    if not liste and lundi == propositions.lundi():
        await propositions.lancer_generation(session, request.app.state.file, POD)
    return [await _sortie_proposition(session, p) for p in liste]


async def _proposition(session, proposition_id: uuid.UUID) -> Proposition:
    p = await session.get(Proposition, proposition_id)
    if p is None:
        raise HTTPException(404, "Proposition introuvable")
    return p


class ModificationProposition(BaseModel):
    contenu: ModificationPublication | None = None
    # Photo envoyée par POST /medias ; null la retire.
    media_id: uuid.UUID | None = None
    budget_propose: float | None = Field(default=None, ge=0, le=1_000_000)
    duree_proposee: int | None = Field(default=None, ge=1, le=365)


@app.patch("/propositions/{proposition_id}", response_model=PropositionSortie)
async def modifier_proposition(proposition_id: uuid.UUID, entree: ModificationProposition,
                               session=Depends(session_db)):
    """Le client corrige le contenu, le budget ou la durée avant d'approuver."""
    p = await _proposition(session, proposition_id)
    if p.statut not in propositions.STATUTS_EN_ATTENTE:
        raise HTTPException(409, "Cette proposition a déjà été traitée")
    champs = entree.model_fields_set
    if "media_id" in champs:
        if entree.media_id is not None:
            media = await session.get(Media, entree.media_id)
            if media is None:
                raise HTTPException(404, "Image introuvable : envoyez-la de nouveau")
        p.media_id = entree.media_id
    if "budget_propose" in champs:
        p.budget_propose = round(entree.budget_propose, 2) if entree.budget_propose else None
    if "duree_proposee" in champs:
        p.duree_proposee = entree.duree_proposee
    if p.budget_propose:
        budget = await propositions.solde(session)
        try:
            propositions.verifier_budget(p.budget_propose, p.duree_proposee, budget["disponible"], propositions.regie(p))
        except propositions.ErreurBudget as e:
            raise HTTPException(422, str(e)) from e
    if entree.contenu is not None:
        contenu = dict(p.contenu)
        contenu.update(
            titre=(entree.contenu.titre or "").strip() or None, texte=entree.contenu.texte.strip(),
            hashtags=[h.strip().lstrip("#") for h in entree.contenu.hashtags if h.strip().lstrip("#")],
            titres=[t.strip() for t in entree.contenu.titres if t.strip()],
            descriptions=[t.strip() for t in entree.contenu.descriptions if t.strip()],
        )
        p.contenu = contenu
    p.statut = "modifiee"
    await session.commit()
    return await _sortie_proposition(session, p)


@app.post("/propositions/{proposition_id}/refuser", response_model=PropositionSortie)
async def refuser_proposition(proposition_id: uuid.UUID, session=Depends(session_db)):
    p = await _proposition(session, proposition_id)
    if p.statut not in propositions.STATUTS_EN_ATTENTE:
        raise HTTPException(409, "Cette proposition a déjà été traitée")
    p.statut = "refusee"
    await session.commit()
    return await _sortie_proposition(session, p)


def _livrable(p: Proposition) -> str:
    c = p.contenu or {}
    lignes = [f"# {p.titre}", "", p.description, ""]
    if c.get("titre"):
        lignes += [f"## {c['titre']}", ""]
    lignes.append(c.get("texte", ""))
    if c.get("hashtags"):
        lignes += ["", " ".join(f"#{h}" for h in c["hashtags"])]
    if p.budget_propose:
        lignes += ["", f"Budget : {p.budget_propose:.2f} € sur {p.duree_proposee or 1} jour(s)."]
    return "\n".join(lignes)


async def _mettre_en_oeuvre(p: Proposition, job: Job, request: Request, session) -> tuple[str, str]:
    """Circuit existant : publication, campagne en pause, ou livrable prêt. Renvoie (statut, compte rendu)."""
    contenu = PublicationApercu.model_validate(p.contenu or {})
    if p.type == "publication":
        reseau = contenu.plateforme
        if reseau not in diffusion.NOMS_RESEAUX:
            return "approuvee", "Contenu prêt : choisissez le réseau depuis la fiche de l'expert."
        nom = diffusion.NOMS_RESEAUX[reseau]
        try:
            c = await diffusion.connexion(session, diffusion.COMPTE_DU_RESEAU[reseau])
        except reseaux.ErreurReseau:
            return "approuvee", f"Contenu prêt : connectez {nom} (onglet Connecteurs) pour le publier."
        if not diffusion.pret_a_publier(c, reseau):
            return "approuvee", f"Contenu prêt : choisissez le compte {nom} dans l'onglet Connecteurs."
        media = await session.get(Media, p.media_id) if p.media_id else None
        if media is not None and not medias.peut_partager():
            media = None
        if reseau in ("instagram", "tiktok") and media is None:
            return "approuvee", f"Contenu prêt : {nom} demande une photo, ajoutez-la sur la proposition."
        await _programmer(job, [contenu], [reseau], datetime.now(timezone.utc), None, media, request, session)
        return "appliquee", f"Publication en cours sur {nom}."
    if p.type == "campagne_sponsorisee":
        marque = await _marque(session)
        jours = p.duree_proposee or 1
        try:
            c = await diffusion.connexion(session, "meta")
            if not c.donnees.get("ad_account") or not c.donnees.get("page_id"):
                raise reseaux.ErreurReseau("choisissez la Page et le compte publicitaire dans l'onglet Connecteurs")
            if not (marque.site or "").startswith(("http://", "https://")):
                raise reseaux.ErreurReseau("renseignez le site de l'entreprise dans « Votre entreprise »")
            plan = {"nom": p.titre, "budget_quotidien_eur": round((p.budget_propose or 0) / jours, 2),
                    "titres": [(contenu.titre or p.titre)[:40]], "descriptions": [contenu.texte[:500] or p.description],
                    "url_finale": marque.site}
            fin = datetime.now(timezone.utc) + timedelta(days=jours)
            media = await session.get(Media, p.media_id) if p.media_id else None
            image = await stockage().lire(media.cle) if media else None
            ressource = await reseaux.meta_creer_campagne(c.donnees, c.jeton, plan, marque.nom or "Annonceur", fin=fin,
                                                          image=image)
        except reseaux.ErreurReseau as e:
            # Une réponse brute de la régie reste dans les journaux ; le client lit un message simple.
            raison = _erreur_reseau(e).detail if re.search(r"\(\d{3}\)|injoignable", str(e)) else str(e)
            return "approuvee", f"Budget réservé. Campagne pas encore créée : {raison.rstrip('.')}."
        session.add(CampagneAds(job_id=job.id, plateforme="meta", nom=plan["nom"], ressource=ressource, plan=plan))
        return "appliquee", (f"Campagne créée en pause sur Meta Ads ({p.budget_propose:.2f} € sur {jours} jour(s)) : "
                             "activez-la dans le Gestionnaire de publicités.")
    return "approuvee", "Contenu prêt dans la fiche de l'expert."


@app.post("/propositions/{proposition_id}/approuver", response_model=PropositionSortie)
async def approuver_proposition(proposition_id: uuid.UUID, request: Request, session=Depends(session_db)):
    """Vérifie le solde, réserve le budget, puis lance le circuit de publication existant."""
    p = await _proposition(session, proposition_id)
    if p.statut not in propositions.STATUTS_EN_ATTENTE:
        raise HTTPException(409, "Cette proposition a déjà été traitée")
    if p.budget_propose:
        # Verrou sur la marque : deux approbations simultanées ne peuvent pas réserver le même argent.
        budget = await propositions.solde(session, verrouiller=True, sauf=p.id)
        try:
            propositions.verifier_budget(p.budget_propose, p.duree_proposee, budget["disponible"], propositions.regie(p))
        except propositions.ErreurBudget as e:
            raise HTTPException(422, str(e)) from e
        p.budget_reserve, p.reserve_le = p.budget_propose, datetime.now(timezone.utc)
    marque = await _marque(session)
    job = Job(demande=f"Proposition de la semaine : {p.titre}", agent=p.expert, origine="chat",
              contexte=marque.en_texte(), statut="termine", approuve=True, resultat=_livrable(p),
              apercu={"publications": [p.contenu]} if p.type in ("publication", "campagne_sponsorisee") else None,
              pod_api=POD)
    session.add(job)
    await session.flush()
    p.job_id, p.statut = job.id, "approuvee"
    if p.media_id:
        # La photo suit la mission : elle apparaît dans la fiche de l'expert et sert à la publication.
        media = await session.get(Media, p.media_id)
        if media is not None and media.job_id is None:
            media.job_id = job.id
    # Réservation et approbation enregistrées avant tout appel externe : un échec n'annule pas l'accord.
    await session.commit()
    p.statut, p.resultat = await _mettre_en_oeuvre(p, job, request, session)
    await session.commit()
    return await _sortie_proposition(session, p)



# --- Brevo : campagnes e-mail ---------------------------------------------------------------------------


class BrevoSortie(BaseModel):
    connecte: bool = False
    compte: str = ""
    expediteur: str | None = None
    liste: str | None = None
    # Expéditeurs validés et listes de contacts, lus en direct.
    options: dict[str, list[dict]] = {}
    erreur: str | None = None


async def _connexion_brevo(session, exiger: bool = True) -> ConnexionReseau | None:
    c = await session.get(ConnexionReseau, cle_espace(session, plateforme="brevo"))
    if c is None and exiger:
        raise HTTPException(409, "Connectez d'abord Brevo (onglet Connecteurs).")
    return c


@app.get("/brevo", response_model=BrevoSortie)
async def lire_brevo(session=Depends(session_db)):
    c = await _connexion_brevo(session, exiger=False)
    if c is None:
        return BrevoSortie()
    sortie = BrevoSortie(connecte=True, compte=c.compte, expediteur=c.donnees.get("expediteur_nom"),
                         liste=c.donnees.get("liste_nom"))
    try:
        sortie.options = await brevo.options(c.jeton)
    except brevo.ErreurBrevo as e:
        sortie.erreur = str(e)
    return sortie


class CleBrevo(BaseModel):
    cle: str = Field(min_length=20, max_length=200)


@app.put("/brevo/cle", response_model=BrevoSortie)
async def connecter_brevo(entree: CleBrevo, session=Depends(session_db)):
    """Vérifie la clé auprès de Brevo avant de l'enregistrer."""
    cle = entree.cle.strip()
    try:
        nom = await brevo.compte(cle)
    except brevo.ErreurBrevo as e:
        raise HTTPException(422, str(e)) from e
    await session.merge(ConnexionReseau(**cle_espace(session, plateforme="brevo"), jeton=cle, compte=nom, donnees={}))
    await session.commit()
    return await lire_brevo(session)


class ChoixBrevo(BaseModel):
    expediteur: str | None = None
    liste: str | None = None


@app.put("/brevo/choix", response_model=BrevoSortie)
async def choisir_brevo(entree: ChoixBrevo, session=Depends(session_db)):
    c = await _connexion_brevo(session)
    try:
        o = await brevo.options(c.jeton)
    except brevo.ErreurBrevo as e:
        raise HTTPException(502, str(e)) from e
    d = dict(c.donnees)
    if entree.expediteur is not None:
        e = next((x for x in o["expediteurs"] if x["id"] == entree.expediteur), None)
        if e is None:
            raise HTTPException(404, "Expéditeur introuvable sur ce compte Brevo")
        d.update(expediteur=e["id"], expediteur_nom=f"{e['nom']} <{e['email']}>")
    if entree.liste is not None:
        l = next((x for x in o["listes"] if x["id"] == entree.liste), None)
        if l is None:
            raise HTTPException(404, "Liste de contacts introuvable sur ce compte Brevo")
        d.update(liste=l["id"], liste_nom=f"{l['nom']} ({l['abonnes']} contacts)")
    c.donnees = d
    await session.commit()
    return await lire_brevo(session)


@app.delete("/brevo", status_code=204)
async def deconnecter_brevo(session=Depends(session_db)):
    await session.execute(delete(ConnexionReseau).where(ConnexionReseau.plateforme == "brevo"))
    await session.commit()


class CampagneEmailEntree(BaseModel):
    # Absent : envoi immédiat.
    quand: datetime | None = None


@app.post("/jobs/{job_id}/campagne-email", response_model=CampagneSortie, status_code=201)
async def envoyer_campagne_email(job_id: uuid.UUID, entree: CampagneEmailEntree, session=Depends(session_db)):
    """Envoie (ou programme) par Brevo l'e-mail d'un livrable approuvé, à la liste de contacts choisie."""
    job = await session.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "Tâche introuvable")
    if not job.approuve:
        raise HTTPException(409, "Approuvez d'abord le livrable")
    emails = [p for p in (await apercu_job(job_id, session)).publications if p.type == "email"]
    if not emails:
        raise HTTPException(409, "Ce livrable ne contient pas d'e-mail à envoyer")
    deja = await session.scalar(select(CampagneAds).where(CampagneAds.job_id == job.id,
                                                          CampagneAds.plateforme == "brevo"))
    if deja:
        raise HTTPException(409, "Cet e-mail a déjà été envoyé")
    c = await _connexion_brevo(session)
    if not c.donnees.get("expediteur") or not c.donnees.get("liste"):
        raise HTTPException(409, "Choisissez l'expéditeur et la liste de contacts dans l'onglet Connecteurs.")
    quand = entree.quand
    if quand is not None:
        if quand.tzinfo is None:
            quand = quand.replace(tzinfo=timezone.utc)
        if quand < datetime.now(timezone.utc) + timedelta(minutes=5):
            raise HTTPException(422, "Programmez l'envoi au moins 5 minutes à l'avance")
    email = emails[0]
    objet = (email.titre or job.demande)[:250]
    try:
        identifiant = await brevo.creer_campagne(
            c.jeton, f"{objet} · Simplmarket", objet, brevo.en_html(email.texte), {"id": c.donnees["expediteur"]},
            c.donnees["liste"], quand,
        )
    except brevo.ErreurBrevo as e:
        raise HTTPException(502, str(e)) from e
    campagne = CampagneAds(job_id=job.id, plateforme="brevo", nom=objet, ressource=identifiant, plan={
        "objet": objet, "liste": c.donnees.get("liste_nom"), "expediteur": c.donnees.get("expediteur_nom"),
        "programmee": quand.isoformat() if quand else None,
    })
    session.add(campagne)
    await session.commit()
    return CampagneSortie.model_validate(campagne, from_attributes=True)



# --- Portefeuille (versements saisis à la main) et rapport de rentabilité -------------------------------


class MouvementEntree(BaseModel):
    type: Literal["versement", "depense"] = "versement"
    categorie: Literal["ia", "pub", "autre"] | None = None
    montant: float = Field(gt=0, le=1_000_000)
    libelle: str = Field(default="", max_length=200)
    jour: date | None = None


@app.get("/portefeuille")
async def lire_portefeuille(session=Depends(session_db)):
    """Versé, dépensé (IA, publicité, autre), solde, et le détail mois par mois."""
    return await portefeuille.rapport(session)


@app.post("/portefeuille/mouvements", status_code=201)
async def ajouter_mouvement(entree: MouvementEntree, session=Depends(session_db)):
    if entree.type == "depense" and entree.categorie is None:
        raise HTTPException(422, "Précisez si la dépense concerne l'IA, la publicité ou autre chose")
    session.add(MouvementPortefeuille(
        type=entree.type, categorie=entree.categorie if entree.type == "depense" else None,
        montant=round(entree.montant, 2), libelle=entree.libelle.strip(),
        jour=entree.jour or datetime.now(timezone.utc).date(),
    ))
    await session.commit()
    return await portefeuille.rapport(session)


@app.delete("/portefeuille/mouvements/{mouvement_id}")
async def supprimer_mouvement(mouvement_id: uuid.UUID, session=Depends(session_db)):
    await session.execute(delete(MouvementPortefeuille).where(MouvementPortefeuille.id == mouvement_id))
    await session.commit()
    return await portefeuille.rapport(session)


@app.get("/portefeuille/rapport.csv")
async def exporter_rapport(session=Depends(session_db)):
    """Le rapport de rentabilité pour un tableur."""
    contenu = portefeuille.en_csv(await portefeuille.rapport(session))
    return Response(contenu, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="simplmarket-rentabilite.csv"'})
