"""Aperçu des publications : découpe un livrable en contenus prêts à poster, pour les montrer au client
tels qu'ils apparaîtront (post de réseau social, annonce Google, e-mail, article).

Mode réel : Claude extrait les publications du livrable (sortie JSON structurée, sans outil).
Mode démo, ou si l'extraction échoue : lecture des titres et tableaux du Markdown.
Le livrable lui-même n'est jamais modifié.
"""
import json
import logging
import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from .generation import ErreurDefinitive, ErreurTemporaire, appeler_modele, simule

log = logging.getLogger(__name__)

# Agents dont les livrables sont destinés à être publiés.
AGENTS_PUBLIES = ("contenu", "social", "ads")

Plateforme = Literal["linkedin", "instagram", "facebook", "x", "tiktok"]
PLATEFORMES: dict[str, Plateforme] = {
    "linkedin": "linkedin", "instagram": "instagram", "facebook": "facebook",
    "tiktok": "tiktok", "twitter": "x", "tweet": "x", "x": "x",
}


class FichePage(BaseModel):
    """Changements proposés pour la Page Facebook ; un champ absent reste tel quel."""
    a_propos: str | None = None
    description: str | None = None
    telephone: str | None = None
    site: str | None = None
    email: str | None = None


class Publication(BaseModel):
    type: Literal["social", "annonce", "email", "article", "page_facebook"]
    plateforme: Plateforme | None = None
    # Titre de l'article, objet de l'e-mail.
    titre: str | None = None
    # Texte du post, corps de l'e-mail ou de l'article (Markdown léger).
    texte: str = ""
    hashtags: list[str] = []
    # Idée de visuel proposée par l'agent, s'il y en a une.
    visuel: str | None = None
    # Annonce Google : titres (30 caractères) et descriptions (90 caractères).
    titres: list[str] = []
    descriptions: list[str] = []
    # Modification de la Page Facebook, et date à laquelle elle a été appliquée.
    fiche: FichePage | None = None
    appliquee_le: str | None = None


class Apercu(BaseModel):
    publications: list[Publication] = Field(default_factory=list)


CHAMPS_FICHE = ("a_propos", "description", "telephone", "site", "email")

SCHEMA = {
    "type": "object",
    "properties": {
        "publications": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "enum": ["social", "annonce", "email", "article", "page_facebook"]},
                    "plateforme": {"anyOf": [{"type": "string", "enum": list(set(PLATEFORMES.values()))}, {"type": "null"}]},
                    "titre": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                    "texte": {"type": "string"},
                    "hashtags": {"type": "array", "items": {"type": "string"}},
                    "visuel": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                    "titres": {"type": "array", "items": {"type": "string"}},
                    "descriptions": {"type": "array", "items": {"type": "string"}},
                    "fiche": {"anyOf": [{
                        "type": "object",
                        "properties": {c: {"anyOf": [{"type": "string"}, {"type": "null"}]} for c in CHAMPS_FICHE},
                        "required": list(CHAMPS_FICHE),
                        "additionalProperties": False,
                    }, {"type": "null"}]},
                },
                "required": ["type", "plateforme", "titre", "texte", "hashtags", "visuel", "titres", "descriptions",
                             "fiche"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["publications"],
    "additionalProperties": False,
}

CONSIGNE = (
    "Tu prépares l'aperçu de publications marketing. À partir du livrable, extrais chaque contenu destiné à être "
    "publié tel quel, sans le réécrire : un post par réseau social (type « social », avec sa plateforme, son texte, "
    "ses hashtags sans le texte du post et l'idée de visuel si elle est donnée), les annonces Google (type « annonce », "
    "avec leurs titres et descriptions), un e-mail ou une lettre d'information (type « email », avec son objet en "
    "titre), un article (type « article »), ou des changements à faire sur la Page Facebook elle-même (type "
    "« page_facebook », avec dans « fiche » le nouveau texte « à propos » en 255 caractères au plus, la description, "
    "le téléphone, le site ou l'e-mail ; laisse à null ce qui ne change pas, et « fiche » à null pour les autres "
    "types). Ignore les tableaux de planning, les budgets et les conseils. "
    "Si rien n'est publiable, renvoie une liste vide."
)


def _hashtags(texte: str) -> tuple[str, list[str]]:
    """Sépare les hashtags de fin de post du texte."""
    lignes = texte.rstrip().split("\n")
    tags: list[str] = []
    while lignes and re.fullmatch(r"(\s*#[\w\-À-ÿ]+)+\s*", lignes[-1]):
        tags = re.findall(r"#([\w\-À-ÿ]+)", lignes.pop()) + tags
    return "\n".join(lignes).strip(), tags


def _sections(markdown: str) -> list[tuple[str, str]]:
    """(titre, contenu) de chaque section de niveau 2 ou 3."""
    morceaux = re.split(r"^#{2,3}\s+(.+)$", markdown, flags=re.M)
    return [(morceaux[i].strip(), morceaux[i + 1].strip()) for i in range(1, len(morceaux) - 1, 2)]


def _tableaux(markdown: str) -> list[list[dict[str, str]]]:
    """Les tableaux Markdown, chacun en liste de lignes {en-tête: valeur}."""
    tableaux = []
    for bloc in re.findall(r"((?:^\|.*\|\s*$\n?)+)", markdown, flags=re.M):
        lignes = [[c.strip() for c in l.strip().strip("|").split("|")] for l in bloc.strip().split("\n")]
        if len(lignes) >= 3 and re.fullmatch(r"[\s:\-|]+", "|".join(lignes[1])):
            tableaux.append([dict(zip([e.lower() for e in lignes[0]], l)) for l in lignes[2:]])
    return tableaux


def lire_markdown(agent: str, demande: str, livrable: str) -> Apercu:
    """Découpage sans IA : sections « Post <plateforme> », tableaux d'annonces, article ou e-mail."""
    publications: list[Publication] = []
    texte_sans_note = re.split(r"\n---\n", livrable)[0]

    if agent == "social":
        for titre, contenu in _sections(texte_sans_note):
            mots = re.findall(r"[a-z]+", titre.lower())
            plateforme = next((PLATEFORMES[m] for m in mots if m in PLATEFORMES), None)
            if plateforme:
                texte, tags = _hashtags(contenu)
                visuel = re.search(r"(?im)^\**(?:idée de )?visuel\**\s*:\s*(.+)$", texte)
                if visuel:
                    texte = texte.replace(visuel.group(0), "").strip()
                publications.append(Publication(type="social", plateforme=plateforme, texte=texte, hashtags=tags,
                                                visuel=visuel.group(1).strip() if visuel else None))

    if agent == "ads":
        for tableau in _tableaux(texte_sans_note):
            titres = [v for ligne in tableau for k, v in ligne.items() if k.startswith("titre") and v]
            descriptions = [v for ligne in tableau for k, v in ligne.items() if k.startswith("description") and v]
            if titres and descriptions:
                publications.append(Publication(type="annonce", titres=titres, descriptions=descriptions))

    if agent == "contenu":
        titre = re.search(r"^#\s+(.+)$", texte_sans_note, flags=re.M)
        corps = re.sub(r"^#\s+.+$\n?", "", texte_sans_note, count=1, flags=re.M).strip()
        est_email = re.search(r"newsletter|lettre d'information|e-?mail|courriel", demande, re.I)
        publications.append(Publication(type="email" if est_email else "article",
                                        titre=titre.group(1).strip() if titre else None, texte=corps))
    return Apercu(publications=publications)


async def preparer(agent: str, demande: str, livrable: str) -> Apercu:
    """Les publications d'un livrable ; liste vide si l'agent ne produit rien à publier."""
    if agent not in AGENTS_PUBLIES:
        return Apercu()
    if not simule():
        try:
            texte = await appeler_modele(
                CONSIGNE, f"Demande : {demande}\n\nLivrable :\n\n{livrable}", effort="low", schema=SCHEMA
            )
            apercu = Apercu.model_validate(json.loads(texte))
            # Seul l'expert Réseaux sociaux s'occupe de la Page Facebook.
            apercu.publications = [p for p in apercu.publications if p.type != "page_facebook" or agent == "social"]
            return apercu
        except (ErreurDefinitive, ErreurTemporaire, ValueError, ValidationError) as e:
            log.warning("Aperçu par Claude impossible, lecture du Markdown : %s", e)
    return lire_markdown(agent, demande, livrable)
