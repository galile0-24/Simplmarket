"""Audit public : quel modèle d'IA et quel crédit choisir, avec la conformité RGPD au premier plan.

Le conseil est calculé par des règles explicites, sans appel à un modèle : la page est publique, elle ne doit
rien coûter à l'agence ni pouvoir être abusée. Les informations RGPD décrivent ce que propose chaque
fournisseur (état vérifié en novembre 2026) ; elles ne remplacent pas la lecture de son contrat (DPA).
"""
import re
from typing import Literal

from pydantic import BaseModel, Field

from .config import settings
from .consommation import PRIX_CLAUDE
from .credits import MONTANT_MAX, packs
from .generation import FOURNISSEURS, modele_de

# Une mission typique (superviseur, expert, relecture) : tokens lus et écrits, recherches web de l'expert.
TOKENS_ENTREE, TOKENS_SORTIE, RECHERCHES = 18_000, 5_000, 3
# Prix publics indicatifs en dollars par million de tokens (entrée, sortie) des modèles par défaut.
PRIX_INDICATIFS = {"deepseek": (0.28, 0.42), "gemini": (0.30, 2.50), "openai": (0.25, 2.00)}

Niveau = Literal["fort", "encadre", "risque"]


class Fournisseur(BaseModel):
    cle: str
    nom: str
    modele: str
    editeur: str
    # fort : traitement possible en Europe ; encadre : transfert hors UE couvert par un contrat (CCT) ;
    # risque : transfert vers un pays sans garanties reconnues, autorités européennes en alerte.
    rgpd: Niveau
    hebergement: str
    entrainement: str
    resume: str
    qualite: int  # 1 à 3
    cout_mission_eur: float


INFOS = {
    "claude": dict(
        editeur="Anthropic · États-Unis", rgpd="encadre", qualite=3,
        hebergement="Hors UE par l'API directe (États-Unis) ; Europe possible via AWS Bedrock ou Google Vertex AI.",
        entrainement="Données de l'API non utilisées pour entraîner les modèles.",
        resume="La meilleure qualité de rédaction et d'analyse. Transferts encadrés par les clauses contractuelles "
               "types de son contrat de traitement (DPA).",
    ),
    "openai": dict(
        editeur="OpenAI · États-Unis", rgpd="fort", qualite=2,
        hebergement="Traitement en Europe possible : projet API créé en région Europe, sans stockage des requêtes.",
        entrainement="Données de l'API non utilisées pour entraîner les modèles.",
        resume="Très bon rapport qualité-prix, avec une option de résidence des données en Europe.",
    ),
    "gemini": dict(
        editeur="Google · États-Unis", rgpd="encadre", qualite=2,
        hebergement="Hors UE par l'API Gemini ; régions européennes disponibles via Google Vertex AI.",
        entrainement="Usage payant (seul ouvert en Europe) : données non utilisées pour l'entraînement.",
        resume="Rapide et économique, couvert par l'avenant de traitement des données de Google Cloud.",
    ),
    "deepseek": dict(
        editeur="DeepSeek · Chine", rgpd="risque", qualite=2,
        hebergement="Données traitées en Chine.",
        entrainement="Conditions d'utilisation des données peu claires pour un usage européen.",
        resume="Très bon marché, mais l'Italie l'a bloqué en 2025 et l'autorité de Berlin juge ses transferts "
               "vers la Chine illicites. À réserver aux contenus sans aucune donnée personnelle.",
    ),
}
SCORE_RGPD = {"fort": 3, "encadre": 2, "risque": 0}


def cout_mission(cle: str) -> float:
    """Prix d'une mission typique pour le client, en euros (marge de l'agence comprise)."""
    if cle == "claude":
        modele = modele_de("claude")
        entree, sortie, _ = next((p for nom, p in PRIX_CLAUDE.items() if modele.startswith(nom)), (4.0, 20.0, 0))
        dollars = (TOKENS_ENTREE * entree + TOKENS_SORTIE * sortie) / 1e6 + RECHERCHES * 0.01
    else:
        entree, sortie = PRIX_INDICATIFS[cle]
        dollars = (TOKENS_ENTREE * entree + TOKENS_SORTIE * sortie) / 1e6
    r = settings()
    return round(dollars * r.taux_usd_eur * (1 + r.marge_credits), 3)


def fournisseurs() -> list[Fournisseur]:
    """Du plus protecteur au moins protecteur des données."""
    liste = [
        Fournisseur(cle=cle, nom=nom, modele=modele_de(cle), cout_mission_eur=cout_mission(cle), **INFOS[cle])
        for cle, nom in FOURNISSEURS.items()
    ]
    return sorted(liste, key=lambda f: (-SCORE_RGPD[f.rgpd], -f.qualite))


class DemandeAudit(BaseModel):
    activite: str = Field(default="", max_length=200)
    missions_par_mois: int = Field(default=20, ge=1, le=2000)
    # aucune : contenus publics ; clients : noms, e-mails, avis… ; sensibles : santé, juridique, RH, finances.
    donnees: Literal["aucune", "clients", "sensibles"] = "clients"
    priorite: Literal["qualite", "cout", "souverainete"] = "souverainete"
    precisions: str = Field(default="", max_length=2000)


class Conseil(BaseModel):
    principal: Fournisseur
    secours: Fournisseur | None
    pourquoi: list[str]
    vigilance: list[str]
    budget_mensuel_eur: float
    # Pack de crédit conseillé, ou None quand la facturation mensuelle convient mieux.
    pack_eur: int | None
    formule: str
    donnees: str


# Mots qui signalent des données sensibles (article 9 du RGPD, secret professionnel, données RH ou bancaires).
SENSIBLE = re.compile(
    r"sant[ée]|m[ée]dic|patient|clinique|pharmac|th[ée]rap|mutuelle|avocat|juridi|notaire|dossier|"
    r"\brh\b|ressources humaines|recrut|salari|paie|banque|bancaire|cr[ée]dit|assurance|enfant|mineur|religi|syndic",
    re.I,
)


def conseiller(d: DemandeAudit) -> Conseil:
    donnees = d.donnees
    if donnees != "sensibles" and SENSIBLE.search(f"{d.activite} {d.precisions}"):
        donnees = "sensibles"
    tous = fournisseurs()
    vigilance: list[str] = []

    candidats = [f for f in tous if donnees == "aucune" or f.rgpd != "risque"]
    if donnees == "sensibles":
        vigilance.append(
            "Votre activité touche à des données sensibles : n'envoyez jamais de dossier nominatif aux agents. "
            "Décrivez des situations anonymisées, et faites signer à vos clients une mention d'information."
        )
        vigilance.append(
            "Activez la résidence européenne chez le fournisseur retenu et conservez son contrat de traitement "
            "(DPA) dans votre registre des traitements."
        )
    if donnees != "aucune":
        vigilance.append("DeepSeek est écarté : ses transferts de données vers la Chine sont contestés par plusieurs "
                         "autorités européennes.")

    def score(f: Fournisseur) -> float:
        moins_cher = min(c.cout_mission_eur for c in candidats)
        economie = moins_cher / f.cout_mission_eur if f.cout_mission_eur else 1
        poids = {
            "qualite": (5.0, 1.0, 1.0),
            "cout": (1.0, 3.0, 1.0),
            "souverainete": (1.0, 1.0, 3.0),
        }[d.priorite]
        return poids[0] * f.qualite / 3 + poids[1] * economie + poids[2] * SCORE_RGPD[f.rgpd] / 3

    # Données sensibles : un modèle traitable en Europe passe toujours en premier, quelle que soit la priorité.
    classes = sorted(candidats, key=lambda f: (donnees == "sensibles" and f.rgpd == "fort", score(f)), reverse=True)
    principal, secours = classes[0], (classes[1] if len(classes) > 1 else None)

    pourquoi = [principal.resume]
    if d.priorite == "qualite" and principal.qualite == 3:
        pourquoi.append("Vous privilégiez la qualité : c'est le modèle le plus fin pour vos textes et analyses.")
    if d.priorite == "cout":
        pourquoi.append(f"Environ {principal.cout_mission_eur:.2f} € par mission, parmi les plus économiques "
                        "compatibles avec vos données.")
    if principal.rgpd == "fort":
        pourquoi.append("Les données peuvent être traitées en Europe, ce qui simplifie votre conformité RGPD.")
    if secours:
        pourquoi.append(f"{secours.nom} prend le relais automatiquement si {principal.nom} est indisponible "
                        "ou à court de crédit.")

    if donnees != "aucune" and principal.rgpd == "encadre":
        europeen = next((f for f in candidats if f.rgpd == "fort"), None)
        vigilance.append(
            f"{principal.nom} traite les données hors de l'Union européenne : mentionnez ce transfert, encadré par des "
            "clauses contractuelles types, dans votre politique de confidentialité"
            + (f", ou choisissez {europeen.nom} pour un traitement en Europe." if europeen else ".")
        )

    budget = round(d.missions_par_mois * principal.cout_mission_eur, 2)
    pack = next((p for p in sorted(packs()) if p >= budget), None)
    if pack and budget <= MONTANT_MAX:
        formule = (f"Un crédit prépayé de {pack} € sur {principal.nom} couvre environ un mois "
                   f"({d.missions_par_mois} missions). Vous rechargez quand vous voulez, sans engagement.")
    else:
        pack = None
        formule = ("Votre volume justifie la facturation mensuelle : enregistrez une carte ou un mandat SEPA, "
                   "vous ne payez que ce que vous consommez, avec une facture chaque mois et des alertes de budget.")
    return Conseil(principal=principal, secours=secours, pourquoi=pourquoi, vigilance=vigilance,
                   budget_mensuel_eur=budget, pack_eur=pack, formule=formule, donnees=donnees)

