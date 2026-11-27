"""Worker ARQ : exécute le graphe d'agents pour chaque tâche mise en file par l'API.

Lancement : arq app.worker.WorkerSettings
Si le pod meurt en pleine tâche, ARQ la redonne à un autre worker, qui reprend
après la dernière étape enregistrée en base.
"""
import hashlib
import json
import logging
import socket
import time
import uuid
from datetime import date, datetime, timezone
from functools import partial

from arq import Retry, cron, func
from arq.connections import RedisSettings
from sqlalchemy import select

from . import telemetrie
from .config import settings
from .db import STATUTS_FINAUX, Affectation, AlerteBudget, ConnexionReseau, Espace, Job, Marque, cle_espace, creer_moteur, creer_sessions, initialiser
from .generation import FOURNISSEURS, IMAGES, LEGER, ErreurDefinitive, ErreurTemporaire, disponible
from .agents import AGENTS
from .graphe import GRAPHE
from .benchmarks import actualiser as actualiser_benchmarks
from .consommation import collecte, enregistrer as enregistrer_consommation
from .credits import AUTORISES, fournisseurs_autorises
from .diffusion import publier as publier_publication
from . import abonnement, boite, facturation, identite, medias, propositions
from .detection import normaliser
from .google import donnees_seo
from .semaine import active, importer, periode
from .stockage import stockage

log = logging.getLogger(__name__)

JOBS_FINIS = telemetrie.MESURES.create_counter("jobs_finis", description="Tâches terminées, par statut et par agent")
JOBS_REPRIS = telemetrie.MESURES.create_counter("jobs_repris", description="Tâches reprises après une interruption")
DUREE_ETAPE = telemetrie.MESURES.create_histogram("duree_etape", unit="s", description="Durée d'une étape des agents")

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
    async with ctx["sessions"](info={"systeme": True}) as session:
        job = await session.get(Job, uuid.UUID(job_id))
        if job is None or job.statut in STATUTS_FINAUX:
            return
        # Tout ce qui suit (historique, modèles choisis, crédits, consommation) appartient au client de la tâche.
        session.info["espace"] = job.espace_id
        sessions_client = partial(ctx["sessions"], info={"espace": job.espace_id})

        if job.statut == "en_cours":
            JOBS_REPRIS.add(1)
            log.info("Reprise de %s après %d étape(s)", job_id, len(job.etapes))
        job.statut = "en_cours"
        job.tentatives += 1
        await session.commit()

        chrono = {"debut": _maintenant(), "t": time.monotonic()}

        async def enregistrer(nom: str, sortie: str, agent: str | None, fournisseur: str) -> None:
            DUREE_ETAPE.record(time.monotonic() - chrono["t"], {"etape": nom})
            if agent:
                job.agent = agent
            # Nouvelle liste (et pas append) pour que SQLAlchemy voie le changement.
            job.etapes = [
                *job.etapes,
                {
                    "nom": nom,
                    "pod": pod,
                    "debut": chrono["debut"],
                    "fin": _maintenant(),
                    "sortie": sortie,
                    "modele": fournisseur,
                },
            ]
            await session.commit()
            chrono.update(debut=_maintenant(), t=time.monotonic())

        async def collecter(cle: str, demande: str, contexte: str) -> str:
            return await donnees_seo(sessions_client, demande, contexte) if cle == "seo" else ""

        etat = {
            "demande": job.demande,
            "contexte": job.contexte,
            "historique": await _historique(session, job),
            "agent": job.agent,
            # Le client ne choisit pas de modèle : chaque poste revient au modèle principal de l'installation
            # (DeepSeek, Claude…), les autres prenant le relais en cas de panne.
            "titulaires": titulaires_principaux(),
            "sorties": {e["nom"]: e["sortie"] for e in job.etapes},
        }
        # Appels aux modèles faits pendant cette tentative : comptés même si elle échoue (ils sont facturés).
        source = "test de charge" if job.origine == "charge" else "mission"
        appels: list = []
        # Mode réel : seuls les modèles qui ont encore du crédit peuvent travailler sur cette mission.
        AUTORISES.set(None if settings().generateur == "simule" else await fournisseurs_autorises(session))
        # Abonnement : modèle léger au-delà de l'enveloppe du mois, pause au-delà du double.
        if job.origine != "charge" and settings().generateur != "simule":
            etat_abonnement = await abonnement.utilisation(session)
            if etat_abonnement["mode"] == "pause":
                _echouer(job, abonnement.message_pause(etat_abonnement["renouvellement"],
                                                       etat_abonnement.get("portefeuille_vide", False)))
                await session.commit()
                return
            LEGER.set(etat_abonnement["mode"] == "allege")
        # Les images jointes passent à côté de l'état du graphe, qui reste inchangé.
        IMAGES.set(await medias.images_du_job(session, job.id))
        try:
            with collecte() as appels:
                final = await GRAPHE.ainvoke(
                    etat, config={"configurable": {"enregistrer": enregistrer, "donnees": collecter}}
                )
        except ErreurTemporaire as e:
            if ctx["job_try"] < settings().max_tentatives:
                await enregistrer_consommation(session, appels, source, job.id)
                await session.commit()
                raise Retry(defer=10 * ctx["job_try"]) from e
            # Le détail reste dans les journaux : il ne doit pas remonter jusqu'à l'interface.
            log.warning("Tâche %s abandonnée : %s", job_id, e)
            _echouer(job, "Le service du modèle reste indisponible après plusieurs essais.")
        except ErreurDefinitive as e:
            _echouer(job, str(e))
        else:
            job.resultat = final["sorties"]["relecture"]
            job.statut = "termine"
            JOBS_FINIS.add(1, {"statut": "termine", "agent": job.agent})
            if job.origine == propositions.ORIGINE:
                # Mission de génération : son livrable relu devient les propositions de la semaine.
                with collecte() as appels_extraction:
                    nombre = await propositions.enregistrer(session, job)
                appels += appels_extraction
                log.info("%d proposition(s) de %s pour la semaine", nombre, job.agent)
        await enregistrer_consommation(session, appels, source, job.id)
        await session.commit()


def titulaires_principaux() -> dict[str, str]:
    """Tous les postes au modèle principal (Gemini par défaut), s'il a une clé ; sinon le graphe garde Claude."""
    principal = settings().fournisseur_principal
    if principal == "claude" or principal not in FOURNISSEURS or not disponible(principal):
        return {}
    return {poste: principal for poste in ("auto", "relecture", *AGENTS)}


async def importer_semaine(ctx: dict, forcer: bool = False) -> None:
    """Met à jour l'équipe de la semaine (planifié chaque lundi, ou demandé depuis l'interface)."""
    await importer(ctx["sessions"], forcer=forcer)


async def publier(ctx: dict, publication_id: str) -> None:
    """Publie à l'heure prévue un post programmé depuis l'interface."""
    await publier_publication(ctx["sessions"], uuid.UUID(publication_id))


async def importer_identite(ctx: dict, espace: str) -> None:
    """Lit le logo et la couleur sur le site du client. Un échec n'est pas retenté avant une nouvelle analyse."""
    async with ctx["sessions"](info={"espace": uuid.UUID(espace)}) as session:
        marque = await session.get(Marque, cle_espace(session))
        if marque is None or not marque.site or marque.identite_site == marque.site:
            return
        site = marque.site
        # La connexion à la base n'est pas gardée pendant la lecture du site.
        await session.commit()
        resultat = await identite.extraire(normaliser(site))
        ancienne, cle = marque.logo_cle, None
        if resultat.logo:
            cle = f"{espace}/logo-{hashlib.sha256(resultat.logo).hexdigest()[:16]}.png"
            try:
                await stockage().ecrire(cle, resultat.logo)
            except OSError:
                # La couleur reste valable ; le logo sera repris à la prochaine analyse du site.
                log.warning("Logo de %s non enregistré", espace)
                cle = ancienne
        marque.logo_cle, marque.couleur, marque.identite_site = cle, resultat.couleur, site
        await session.commit()
        if ancienne and ancienne != cle:
            await stockage().supprimer(ancienne)


async def benchmarks(ctx: dict) -> None:
    """Met à jour les benchmarks des modèles (planifié chaque jour)."""
    await actualiser_benchmarks(ctx["sessions"])


def _echouer(job: Job, message: str) -> None:
    job.statut = "echec"
    job.erreur = message
    JOBS_FINIS.add(1, {"statut": "echec", "agent": job.agent})


async def facture_mensuelle(ctx: dict) -> None:
    """Le 1er du mois : facture de la consommation du mois écoulé non payée par un crédit prépayé."""
    periode = facturation.periode_precedente(datetime.now(timezone.utc))
    for espace in await _espaces(ctx):
        async with ctx["sessions"](info={"espace": espace}) as session:
            try:
                facture = await facturation.facturer_mois(session, periode)
            except Exception:
                # Un client en erreur n'empêche pas de facturer les autres ; le cron réessaie (idempotent).
                log.exception("Facture %s de l'espace %s impossible", periode, espace)
                continue
            if facture:
                log.info("Facture %s de %s : %.2f € TTC (%s)", periode, espace, facture.montant_ttc, facture.statut)


async def alertes_budget(ctx: dict) -> None:
    for espace in await _espaces(ctx, avec_alertes=True):
        async with ctx["sessions"](info={"espace": espace}) as session:
            for alerte in await facturation.verifier_alertes(session):
                log.info("Alerte de budget franchie (%s) : %.0f €", espace, alerte.seuil_eur)


async def relever_boites(ctx: dict) -> None:
    """Toutes les 5 minutes : une relève par client ayant un compte Meta ou LinkedIn, répartie entre les workers.

    L'identifiant de tâche contient le créneau : si la relève précédente d'un client n'a pas fini, elle n'est
    pas doublée.
    """
    creneau = int(time.time() // 300)
    async with ctx["sessions"](info={"systeme": True}) as session:
        espaces = (await session.scalars(
            select(ConnexionReseau.espace_id).where(ConnexionReseau.plateforme.in_(("meta", "linkedin"))).distinct()
        )).all()
    for espace in espaces:
        await ctx["redis"].enqueue_job("relever_boite", str(espace), _job_id=f"boite-{espace}-{creneau}")


async def relever_boite(ctx: dict, espace: str) -> None:
    async with ctx["sessions"](info={"espace": uuid.UUID(espace)}) as session:
        erreurs = await boite.relever(session)
    if erreurs:
        log.info("Relève de la boîte de %s : %s", espace, "; ".join(erreurs))
    await ctx["redis"].set(f"boite-erreurs:{espace}", json.dumps(erreurs), ex=86400)


async def propositions_de_la_semaine(ctx: dict) -> None:
    """Chaque lundi : chaque client reçoit les propositions de ses experts (une génération par client et par semaine)."""
    for espace in await _espaces(ctx):
        await ctx["redis"].enqueue_job("generer_propositions", str(espace),
                                       _job_id=f"propositions-{espace}-{propositions.lundi()}")


async def generer_propositions(ctx: dict, espace: str) -> None:
    async with ctx["sessions"](info={"espace": uuid.UUID(espace)}) as session:
        await propositions.lancer_generation(session, ctx["redis"], socket.gethostname())


async def _espaces(ctx: dict, avec_alertes: bool = False) -> list[uuid.UUID]:
    """Les clients à traiter par une tâche planifiée (ceux qui ont une alerte, pour les alertes)."""
    async with ctx["sessions"](info={"systeme": True}) as session:
        requete = select(AlerteBudget.espace_id).distinct() if avec_alertes else select(Espace.id)
        return list((await session.scalars(requete)).all())


async def demarrage(ctx: dict) -> None:
    logging.basicConfig(level=logging.INFO)
    telemetrie.configurer()
    ctx["moteur"] = creer_moteur()
    await initialiser(ctx["moteur"])
    ctx["sessions"] = creer_sessions(ctx["moteur"])
    if active():
        # Un seul import par semaine même si plusieurs workers démarrent : l'identifiant de tâche est unique.
        await ctx["redis"].enqueue_job("importer_semaine", _job_id=f"semaine-{periode(date.today())[1]}")
    if settings().artificial_analysis_key:
        await ctx["redis"].enqueue_job("benchmarks", _job_id=f"benchmarks-{date.today()}")
    log.info("Worker prêt sur %s (générateur : %s)", socket.gethostname(), settings().generateur)


async def arret(ctx: dict) -> None:
    await ctx["moteur"].dispose()


class WorkerSettings:
    functions = [traiter_job, func(importer_semaine, timeout=1800, max_tries=1), func(benchmarks, max_tries=1),
                 func(publier, max_tries=1), func(relever_boite, max_tries=1, timeout=120),
                 func(importer_identite, max_tries=1, timeout=40, keep_result=0),
                 func(generer_propositions, max_tries=1, timeout=120)]
    cron_jobs = [
        cron(importer_semaine, weekday=0, hour=6, minute=0, timeout=1800, max_tries=1),
        cron(benchmarks, hour=5, minute=0, max_tries=1),
        cron(propositions_de_la_semaine, weekday=0, hour=7, minute=0, max_tries=1),
        cron(facture_mensuelle, day=1, hour=2, minute=0, max_tries=3),
        # Toutes les 15 minutes : une alerte ne part qu'une fois par mois et par seuil.
        cron(alertes_budget, minute={0, 15, 30, 45}, max_tries=1),
        # Filet de sécurité du webhook Meta, et seule source pour LinkedIn (pas de webhook de commentaires).
        cron(relever_boites, minute=set(range(0, 60, 5)), max_tries=1),
    ]
    on_startup = demarrage
    on_shutdown = arret
    redis_settings = RedisSettings.from_dsn(settings().redis_url)
    job_timeout = settings().job_timeout
    max_tries = settings().max_tentatives
    max_jobs = settings().jobs_par_worker
