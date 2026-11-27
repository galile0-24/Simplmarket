"""Catalogue des thèmes visuels : l'habillage des agents selon le secteur du client.

Un thème ne change que la présentation (intitulés, personnages, accroches, avatars, vocabulaire).
Les rôles, le graphe des agents et le remplacement automatique restent les mêmes pour tous les thèmes.

Chaque thème est un fichier JSON de ce dossier, validé au chargement : un thème qui ne couvre pas
les neuf rôles, ou mal formé, fait échouer le démarrage avec un message qui dit quoi corriger.
"""
import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

DOSSIER = Path(__file__).parent

# Clés de rôle stables, partagées par tous les thèmes.
ROLES = ("supervisor", "content", "seo", "ads", "market_watch", "social", "reporting", "reviewer", "bench")

# Clé de rôle -> clé interne des agents (le graphe LangGraph garde ses clés).
CLES_INTERNES = {
    "supervisor": "auto",
    "content": "contenu",
    "seo": "seo",
    "ads": "ads",
    "market_watch": "veille",
    "social": "social",
    "reporting": "reporting",
    "reviewer": "relecture",
    "bench": "banc",
}

THEME_PAR_DEFAUT = "neutral"

Couleur = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Avatar(Strict):
    """Pastille dessinée : couleurs, motif et un symbole court (numéro, initiales ou pictogramme)."""

    couleur: Couleur
    secondaire: Couleur
    encre: Couleur
    motif: Literal["uni", "rayures", "damier"] = "uni"
    symbole: str = Field(min_length=1, max_length=3)
    # Texte alternatif lu par les lecteurs d'écran.
    alt: str = Field(min_length=3)


class Role(Strict):
    # Intitulé dans l'univers du thème (« Chef de cuisine », « Gardien »…).
    title: str = Field(min_length=2, max_length=40)
    persona_name: str = Field(min_length=2, max_length=40)
    # Ce que ce rôle fait pour le client, en langage simple.
    tagline: str = Field(min_length=10, max_length=90)
    avatar: Avatar


class Vocabulaire(Strict):
    team: str = Field(min_length=2)
    mission: str = Field(min_length=2)
    missions: str = Field(min_length=2)
    deliverable_ready: str = Field(min_length=2)
    substitute: str = Field(min_length=2)
    # Les quatre étapes du parcours : demande reçue -> expert au travail -> relecture -> prêt.
    step_received: str = Field(min_length=2)
    step_working: str = Field(min_length=2)
    step_review: str = Field(min_length=2)
    step_ready: str = Field(min_length=2)


class Niveaux(Strict):
    """Libellés des trois niveaux de note (équivalents de bronze, argent, or)."""

    bronze: str = Field(min_length=2)
    silver: str = Field(min_length=2)
    gold: str = Field(min_length=2)


class Theme(Strict):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    label: str = Field(min_length=2, max_length=30)
    description: str = Field(min_length=10)
    sectors: list[str]
    vocabulary: Vocabulaire
    roles: dict[str, Role]
    tiers: Niveaux

    @model_validator(mode="after")
    def couvre_les_neuf_roles(self) -> "Theme":
        manquants = [r for r in ROLES if r not in self.roles]
        inconnus = [r for r in self.roles if r not in ROLES]
        if manquants or inconnus:
            raise ValueError(f"rôles manquants : {manquants or 'aucun'} ; rôles inconnus : {inconnus or 'aucun'}")
        return self


class Sensibles(Strict):
    """Secteurs où un habillage ludique serait déplacé : le thème neutre est imposé."""

    sensitive_sectors: list[str] = Field(min_length=1)


class ErreurCatalogue(Exception):
    pass


def charger(dossier: Path = DOSSIER) -> tuple[dict[str, Theme], list[str]]:
    """Charge et valide tous les thèmes du dossier, et la liste des secteurs sensibles."""
    themes: dict[str, Theme] = {}
    for fichier in sorted(dossier.glob("*.json")):
        if fichier.name.startswith("_"):
            continue
        try:
            theme = Theme.model_validate(json.loads(fichier.read_text(encoding="utf-8")))
        except (ValueError, ValidationError) as e:
            raise ErreurCatalogue(f"Thème invalide dans {fichier.name} : {e}") from e
        if theme.id != fichier.stem:
            raise ErreurCatalogue(f"{fichier.name} : l'id « {theme.id} » doit être le nom du fichier")
        themes[theme.id] = theme
    if THEME_PAR_DEFAUT not in themes:
        raise ErreurCatalogue(f"Le thème « {THEME_PAR_DEFAUT} » est obligatoire : c'est le thème de repli")
    try:
        sensibles = Sensibles.model_validate_json((dossier / "_sensibles.json").read_text(encoding="utf-8"))
    except (OSError, ValidationError) as e:
        raise ErreurCatalogue(f"Liste des secteurs sensibles invalide (_sensibles.json) : {e}") from e
    return themes, sensibles.sensitive_sectors


CATALOGUE, SECTEURS_SENSIBLES = charger()


def est_sensible(texte: str) -> bool:
    """Vrai si le texte (secteur, titre, URL) évoque un secteur sensible."""
    texte = texte.lower()
    return any(secteur.lower() in texte for secteur in SECTEURS_SENSIBLES)
