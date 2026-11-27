"""Propositions de la semaine : chaque lundi, les experts proposent d'eux-mêmes des actions au client.

Génération : une mission par expert concerné passe par le graphe habituel (superviseur -> agent -> relecture),
avec une consigne qui lui demande ses propositions. Le livrable relu est ensuite découpé en propositions
(sortie JSON structurée). Rien ne part sans l'approbation du client.

Budget : le client fixe une enveloppe publicitaire mensuelle. Chaque proposition approuvée en réserve une
part ; le solde disponible est l'enveloppe moins ce qui est réservé ce mois-ci. La dépense réelle est payée
par le client à la régie (Meta, Google), sur son propre compte publicitaire.
"""
import json
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select

from .apercu import Publication
from .db import ConnexionGoogle, ConnexionReseau, Job, Marque, Proposition, cle_espace
from .generation import ErreurDefinitive, ErreurTemporaire, appeler_modele, simule
from .portefeuille import rapport

log = logging.getLogger(__name__)

# Origine des missions de génération : absentes des conversations et de l'activité des experts.
ORIGINE = "propose"
TYPES = ("publication", "campagne_sponsorisee", "article", "reglage")
STATUTS_EN_ATTENTE = ("proposee", "modifiee")

# Budget quotidien minimum accepté par chaque régie (en euros).
MIN_JOUR_EUR = {"meta": 1.0, "google": 1.0, "linkedin": 10.0}
# Coût pour mille personnes touchées, fourchette prudente (sert à l'estimation de portée affichée au client).
CPM_EUR = {"meta": (5.0, 10.0), "google": (3.0, 8.0), "linkedin": (25.0, 45.0)}
REGIE_DE_PLATEFORME = {"facebook": "meta", "instagram": "meta", "linkedin": "linkedin", "google": "google"}


class ErreurBudget(ValueError):
    """Montant refusé : le message s'affiche tel quel au client."""


def lundi(jour: date | None = None) -> date:
    jour = jour or datetime.now(timezone.utc).date()
    return jour - timedelta(days=jour.weekday())


def regie(proposition: Proposition) -> str:
    return REGIE_DE_PLATEFORME.get((proposition.contenu or {}).get("plateforme") or "", "meta")


def portee(budget: float, duree: int, regie_: str = "meta") -> tuple[int, int]:
    """Personnes touchées, estimation basse et haute."""
    bas, haut = CPM_EUR.get(regie_, CPM_EUR["meta"])
    return round(budget / haut * 1000), round(budget / bas * 1000)


# --- Budget -------------------------------------------------------------------------------------


def debut_du_mois(maintenant: datetime | None = None) -> datetime:
    m = maintenant or datetime.now(timezone.utc)
    return m.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


async def reserve_du_mois(session, sauf=None) -> float:
    requete = select(func.coalesce(func.sum(Proposition.budget_reserve), 0.0)).where(
        Proposition.reserve_le >= debut_du_mois()
    )
    if sauf is not None:
        requete = requete.where(Proposition.id != sauf)
    return float(await session.scalar(requete) or 0)


async def solde(session, verrouiller: bool = False, sauf=None) -> dict:
    """Enveloppe du mois, part déjà réservée et solde disponible.

    verrouiller : la ligne de marque est verrouillée jusqu'à la fin de la transaction, pour que deux
    approbations simultanées ne réservent pas deux fois le même argent.
    """
    marque = await session.get(Marque, cle_espace(session), with_for_update=verrouiller)
    enveloppe = float(marque.budget_pub_mensuel_eur or 0) if marque else 0.0
    reserve = await reserve_du_mois(session, sauf=sauf)
    disponible = max(enveloppe - reserve, 0)
    # Portefeuille rempli à la main : on ne propose jamais plus que l'argent qui reste dedans.
    r = await rapport(session)
    if r["actif"]:
        disponible = min(disponible, max(r["solde"], 0))
    return {"enveloppe": enveloppe, "reserve": round(reserve, 2), "disponible": round(disponible, 2),
            "portefeuille": r["solde"] if r["actif"] else None}


def verifier_budget(budget: float | None, duree: int | None, disponible: float, regie_: str) -> None:
    """Refuse un montant au-dessus du solde ou un budget quotidien sous le minimum de la régie."""
    if not budget:
        return
    if budget < 0:
        raise ErreurBudget("Le budget ne peut pas être négatif.")
    if budget > disponible + 1e-9:
        raise ErreurBudget(
            f"Ce budget ({budget:.2f} €) dépasse votre solde publicitaire disponible ({disponible:.2f} €). "
            "Baissez le montant ou augmentez la part publicité de votre budget dans l'onglet Budget."
        )
    jours = duree or 1
    if jours < 1:
        raise ErreurBudget("La durée doit être d'au moins un jour.")
    minimum = MIN_JOUR_EUR.get(regie_, 1.0)
    if budget / jours < minimum:
        raise ErreurBudget(
            f"Le budget par jour ({budget / jours:.2f} €) est sous le minimum de la plateforme "
            f"({minimum:.2f} € par jour). Augmentez le montant ou raccourcissez la durée."
        )


# --- Génération ---------------------------------------------------------------------------------

EXPERTS_PROPOSANTS = ("social", "ads", "seo", "contenu")

CONSIGNE_EXPERT = (
    "PROPOSITIONS DE LA SEMAINE. Personne ne t'a rien demandé : propose toi-même, pour cette semaine, "
    "de 3 à 7 actions concrètes et utiles à cette entreprise, classées de la plus importante à la moins importante. "
    "Pour chaque action : un titre court, une ou deux phrases qui expliquent pourquoi, le type (publication, "
    "campagne sponsorisée, article ou réglage), et le contenu prêt à l'emploi (le texte du post avec sa plateforme, "
    "l'article, ou le réglage à faire). Pour une campagne sponsorisée, donne un budget total en euros et une durée "
    "en jours. Ne dépasse pas le solde publicitaire indiqué, sauf si une action le mérite vraiment (le client "
    "pourra ajuster). N'invente aucun chiffre sur l'entreprise."
)


async def contexte_client(session) -> str:
    """Ce que l'expert doit savoir pour proposer : réseaux connectés, solde, missions récentes."""
    reseaux = [c.plateforme for c in (await session.scalars(select(ConnexionReseau))).all()]
    google = await session.get(ConnexionGoogle, cle_espace(session))
    budget = await solde(session)
    recentes = (await session.scalars(
        select(Job.demande).where(Job.origine == "chat").order_by(Job.cree_le.desc()).limit(5)
    )).all()
    lignes = [
        f"Comptes connectés : {', '.join(reseaux + (['Google'] if google else [])) or 'aucun'}",
        f"Solde publicitaire disponible ce mois-ci : {budget['disponible']:.2f} € "
        f"(enveloppe {budget['enveloppe']:.2f} €)",
    ]
    if recentes:
        lignes.append("Dernières missions confiées : " + " ; ".join(d[:120] for d in recentes))
    return "\n".join(lignes)


def experts_concernes(reseaux: list[str], compte_pub: bool) -> list[str]:
    """Réseaux sociaux s'il y a un réseau, Publicité s'il y a un compte publicitaire, SEO et Contenu toujours."""
    experts = []
    if reseaux:
        experts.append("social")
    if compte_pub:
        experts.append("ads")
    return experts + ["seo", "contenu"]


class PropositionExtraite(BaseModel):
    titre: str
    description: str = ""
    priorite: int = Field(default=3, ge=1, le=9)
    type: Literal["publication", "campagne_sponsorisee", "article", "reglage"]
    contenu: Publication
    budget_propose: float | None = None
    duree_proposee: int | None = None


class Extraction(BaseModel):
    propositions: list[PropositionExtraite] = Field(default_factory=list)


def _nul(t: str) -> dict:
    return {"anyOf": [{"type": t}, {"type": "null"}]}


SCHEMA = {
    "type": "object",
    "properties": {"propositions": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "titre": {"type": "string"},
            "description": {"type": "string"},
            "priorite": {"type": "integer"},
            "type": {"type": "string", "enum": list(TYPES)},
            "plateforme": _nul("string"),
            "titre_contenu": _nul("string"),
            "texte": {"type": "string"},
            "hashtags": {"type": "array", "items": {"type": "string"}},
            "budget_propose": _nul("number"),
            "duree_proposee": _nul("integer"),
        },
        "required": ["titre", "description", "priorite", "type", "plateforme", "titre_contenu", "texte", "hashtags",
                     "budget_propose", "duree_proposee"],
        "additionalProperties": False,
    }}},
    "required": ["propositions"],
    "additionalProperties": False,
}

CONSIGNE_EXTRACTION = (
    "Tu découpes le livrable d'un expert marketing en propositions d'actions. Pour chacune : son titre, sa "
    "justification (description), sa priorité (1 = la plus importante), son type, la plateforme (facebook, "
    "instagram, linkedin, tiktok, google ou null), le titre du contenu s'il y en a un (titre d'article), le texte "
    "prêt à publier sans le réécrire, ses hashtags sans le #, et pour une campagne sponsorisée son budget total en "
    "euros et sa durée en jours (sinon null). Garde au plus 7 propositions."
)


def _vers_extraction(donnees: dict) -> Extraction:
    propositions = []
    for p in donnees.get("propositions", []):
        plateforme = p.get("plateforme")
        type_contenu = "social" if p["type"] in ("publication", "campagne_sponsorisee") else "article"
        propositions.append(PropositionExtraite(
            titre=p["titre"], description=p.get("description", ""), priorite=min(max(int(3 if p.get("priorite") is None else p["priorite"]), 1), 9),
            type=p["type"], budget_propose=p.get("budget_propose"), duree_proposee=p.get("duree_proposee"),
            contenu=Publication(type=type_contenu, plateforme=plateforme if plateforme in
                                ("linkedin", "instagram", "facebook", "x", "tiktok") else None,
                                titre=p.get("titre_contenu"), texte=p.get("texte", ""), hashtags=p.get("hashtags", [])),
        ))
    return Extraction(propositions=propositions)


def exemples(expert: str) -> Extraction:
    """Mode démo : des propositions plausibles, sans appel à un modèle."""
    social = Publication(type="social", plateforme="instagram",
                         texte="Dans les coulisses : une journée avec notre équipe, du premier café à la dernière commande.",
                         hashtags=["coulisses", "artisan"])
    jeux = {
        "social": [
            PropositionExtraite(titre="Réel sponsorisé : vos coulisses", priorite=1, type="campagne_sponsorisee",
                                description="Les vidéos de coulisses touchent de nouveaux clients près de chez vous.",
                                contenu=social, budget_propose=100, duree_proposee=7),
            PropositionExtraite(titre="Post Facebook : l'offre du moment", priorite=2, type="publication",
                                description="Rappeler votre offre en début de semaine, quand vos abonnés planifient.",
                                contenu=Publication(type="social", plateforme="facebook",
                                                    texte="Cette semaine, profitez de notre offre du moment : passez nous voir !",
                                                    hashtags=["offre"])),
            PropositionExtraite(titre="Story : question à vos abonnés", priorite=3, type="publication",
                                description="Une question simple fait réagir et remonte vos publications.",
                                contenu=Publication(type="social", plateforme="instagram",
                                                    texte="Votre produit préféré chez nous ? Répondez en commentaire !")),
        ],
        "ads": [
            PropositionExtraite(titre="Campagne locale Facebook", priorite=2, type="campagne_sponsorisee",
                                description="Toucher les habitants à 5 km pendant le week-end.",
                                contenu=Publication(type="social", plateforme="facebook",
                                                    texte="Ce week-end, venez découvrir nos nouveautés."),
                                budget_propose=30, duree_proposee=3),
        ],
        "seo": [
            PropositionExtraite(titre="Compléter la description de votre fiche", priorite=2, type="reglage",
                                description="Une description plus précise aide Google à vous montrer aux bonnes recherches.",
                                contenu=Publication(type="article", titre="Nouvelle description",
                                                    texte="Votre activité, votre ville et vos points forts en deux phrases.")),
        ],
        "contenu": [
            PropositionExtraite(titre="Article : vos 5 questions les plus fréquentes", priorite=3, type="article",
                                description="Répondre aux questions de vos clients attire des visites depuis Google.",
                                contenu=Publication(type="article", titre="Vos questions, nos réponses",
                                                    texte="## 1. Quels sont vos horaires ?\n\nNous vous accueillons…")),
        ],
    }
    return Extraction(propositions=jeux.get(expert, []))


async def extraire(expert: str, livrable: str) -> Extraction:
    if simule():
        return exemples(expert)
    try:
        texte = await appeler_modele(CONSIGNE_EXTRACTION, livrable, effort="low", schema=SCHEMA)
        return _vers_extraction(json.loads(texte))
    except (ErreurDefinitive, ErreurTemporaire, ValueError, ValidationError, KeyError) as e:
        log.warning("Propositions illisibles pour %s : %s", expert, e)
        return Extraction()


async def enregistrer(session, job: Job) -> int:
    """Transforme le livrable relu d'une mission de génération en propositions de la semaine."""
    extraction = await extraire(job.agent, job.resultat or "")
    semaine = lundi(job.cree_le.date() if job.cree_le else None)
    triees = sorted(extraction.propositions, key=lambda p: p.priorite)[:7]
    for p in triees:
        session.add(Proposition(
            expert=job.agent, titre=p.titre[:200], description=p.description, priorite=p.priorite, type=p.type,
            contenu=p.contenu.model_dump(), budget_propose=p.budget_propose,
            duree_proposee=p.duree_proposee if p.budget_propose else None, semaine=semaine,
        ))
    return len(triees)


async def lancer_generation(session, file, pod: str) -> list[Job]:
    """Crée et met en file les missions de génération de la semaine, si elles n'existent pas encore.

    Idempotent : une semaine qui a déjà des propositions, ou des missions de génération, n'en reçoit pas d'autres.
    """
    semaine = lundi()
    debut = datetime.combine(semaine, datetime.min.time(), tzinfo=timezone.utc)
    deja = await session.scalar(select(func.count()).select_from(Proposition).where(Proposition.semaine == semaine))
    deja = deja or await session.scalar(
        select(func.count()).select_from(Job).where(Job.origine == ORIGINE, Job.cree_le >= debut)
    )
    if deja:
        return []
    connexions = (await session.scalars(select(ConnexionReseau))).all()
    compte_pub = any(c.donnees.get("ad_account") for c in connexions)
    marque = await session.get(Marque, cle_espace(session))
    contexte = (marque.en_texte() if marque else "")
    infos = await contexte_client(session)
    jobs = []
    sociaux = [c.plateforme for c in connexions if c.plateforme in ("meta", "linkedin", "tiktok")]
    for expert in experts_concernes(sociaux, compte_pub):
        job = Job(demande=f"{CONSIGNE_EXPERT}\n\n{infos}", agent=expert, origine=ORIGINE,
                  contexte=contexte, pod_api=pod)
        session.add(job)
        jobs.append(job)
    await session.commit()
    for job in jobs:
        await file.enqueue_job("traiter_job", str(job.id), _job_id=str(job.id))
    return jobs
