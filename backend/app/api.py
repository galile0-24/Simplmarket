"""API HTTP : crée les tâches, les met en file et expose leur état.

Lancement : uvicorn app.api:app --host 0.0.0.0 --port 8000
Aucune route n'attend les agents : elles répondent tout de suite, le worker fait le travail.
"""
import secrets
import socket
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from prometheus_client import Counter, make_asgi_app
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select, text

from .agents import AGENTS
from .config import settings
from .generation import FOURNISSEURS, ErreurDefinitive, ErreurTemporaire, disponible, extraire_plan_ads, modele_de
from .semaine import active as semaine_active
from . import google
from .db import Affectation, Benchmark, CampagneAds, ConnexionGoogle, Job, JoueurSemaine, Marque, Objectif, Semaine, creer_moteur, creer_sessions, initialiser

POD = socket.gethostname()
JOBS_CREES = Counter("jobs_crees_total", "Tâches confiées aux agents", ["agent"])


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
    JOBS_CREES.labels(agent).inc()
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
    """Validation humaine du livrable."""
    job = await session.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "Tâche introuvable")
    if job.statut != "termine":
        raise HTTPException(409, "Seul un livrable terminé peut être approuvé")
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
    await session.merge(Affectation(agent=cle, modele=entree.modele))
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
    connexion = await session.get(ConnexionGoogle, 1)
    if connexion is None:
        raise HTTPException(409, "Aucun compte Google connecté (onglet Connexions)")
    try:
        return await google.jeton_acces(connexion.jeton)
    except google.ErreurGoogle as e:
        raise HTTPException(502, str(e)) from e


@app.get("/google", response_model=GoogleSortie)
async def etat_google(session=Depends(session_db)):
    sortie = GoogleSortie(configure=google.configure(), ads_configure=google.ads_configure())
    connexion = await session.get(ConnexionGoogle, 1)
    if connexion:
        sortie.connecte, sortie.email, sortie.site_search_console = True, connexion.email, connexion.site_search_console
        try:
            sortie.sites = await google.sites(await google.jeton_acces(connexion.jeton))
        except google.ErreurGoogle as e:
            sortie.erreur = str(e)
    return sortie


@app.get("/google/connexion")
async def connecter_google(request: Request):
    """Redirige vers l'écran de consentement Google (Search Console en lecture, Google Ads)."""
    if not google.configure():
        raise HTTPException(409, "Application Google non configurée (GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET)")
    # Jeton anti-falsification, valable 10 minutes, vérifié au retour.
    etat = secrets.token_urlsafe(24)
    await request.app.state.file.set(f"google-etat:{etat}", "1", ex=600)
    return RedirectResponse(google.url_autorisation(etat))


@app.get("/google/retour")
async def retour_google(
    request: Request, state: str = "", code: str = "", error: str = "", session=Depends(session_db)
):
    interface = settings().url_interface
    if error or not code or not await request.app.state.file.getdel(f"google-etat:{state}"):
        return RedirectResponse(f"{interface}/?google=refus")
    try:
        jeton, email = await google.echanger_code(code)
    except google.ErreurGoogle:
        return RedirectResponse(f"{interface}/?google=erreur")
    ancienne = await session.get(ConnexionGoogle, 1)
    await session.merge(ConnexionGoogle(
        id=1, jeton=jeton, email=email, site_search_console=ancienne.site_search_console if ancienne else "",
    ))
    await session.commit()
    return RedirectResponse(f"{interface}/?google=ok")


@app.put("/google/site", response_model=GoogleSortie)
async def choisir_site(entree: SiteEntree, session=Depends(session_db)):
    connexion = await session.get(ConnexionGoogle, 1)
    if connexion is None:
        raise HTTPException(409, "Aucun compte Google connecté")
    connexion.site_search_console = entree.site
    await session.commit()
    return await etat_google(session)


@app.delete("/google", status_code=204)
async def deconnecter_google(session=Depends(session_db)):
    connexion = await session.get(ConnexionGoogle, 1)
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
        raise HTTPException(502, str(e)) from e


@app.get("/google-ads/campagnes", response_model=list[CampagneSortie])
async def lister_campagnes(session=Depends(session_db)):
    campagnes = (await session.scalars(select(CampagneAds).order_by(CampagneAds.cree_le.desc()))).all()
    sorties = [CampagneSortie.model_validate(c, from_attributes=True) for c in campagnes]
    connexion = await session.get(ConnexionGoogle, 1)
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
        raise HTTPException(409, "Google Ads non configuré (GOOGLE_ADS_DEVELOPER_TOKEN / GOOGLE_ADS_CUSTOMER_ID)")
    jeton = await _jeton_google(session)
    try:
        plan = google.valider_plan(await extraire_plan_ads(job.demande, job.resultat, (await _marque(session)).site))
        ressource = await google.creer_campagne(jeton, plan)
    except (google.ErreurGoogle, ErreurDefinitive, ErreurTemporaire) as e:
        raise HTTPException(502, str(e)) from e
    campagne = CampagneAds(job_id=job.id, nom=plan["nom"], ressource=ressource, plan=plan)
    session.add(campagne)
    await session.commit()
    return CampagneSortie.model_validate(campagne, from_attributes=True)
