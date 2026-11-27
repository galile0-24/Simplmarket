"""Détection du secteur d'un client à partir de son site, pour choisir l'habillage des agents.

Mode réel : Claude lit la page (outil web_fetch) et répond selon le catalogue des thèmes.
Mode démo : mots-clés sur l'URL, le titre et la description de la page, sans appel à une IA.

Dans les deux cas, les mêmes règles décident du thème : secteur sensible -> neutre ; confiance
inférieure à 0,6 -> neutre, avec le thème détecté proposé en suggestion ; sinon le thème détecté.
Toute erreur (site illisible, réponse inexploitable) ramène au thème neutre avec un message clair.
"""
import html
import json
import logging
import re
from typing import Literal
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field, ValidationError

from .generation import ErreurDefinitive, ErreurTemporaire, appeler_modele, simule
from .identite import AdresseRefusee, en_texte, telecharger
from .themes import CATALOGUE, SECTEURS_SENSIBLES, THEME_PAR_DEFAUT, est_sensible

log = logging.getLogger(__name__)

SEUIL_CONFIANCE = 0.6
TAILLE_PAGE = 300_000
RoleMission = Literal["content", "seo", "ads", "market_watch", "social", "reporting"]


class Mission(BaseModel):
    label: str = Field(min_length=3, max_length=80)
    role_key: RoleMission
    brief: str = Field(min_length=5, max_length=400)


class ChampsMarque(BaseModel):
    name: str | None = None
    target: str | None = None
    tone: str | None = None


class Reponse(BaseModel):
    """Réponse attendue de Claude (et produite par la détection de démonstration)."""

    sector: str
    theme_id: str
    confidence: float = Field(ge=0, le=1)
    sensitive: bool = False
    reason: str
    brand: ChampsMarque = ChampsMarque()
    suggested_missions: list[Mission] = []


class Detection(BaseModel):
    """Résultat renvoyé à l'interface, après application des règles de décision."""

    ok: bool
    theme_id: str
    # Thème détecté mais pas appliqué, faute de certitude suffisante.
    suggested_theme_id: str | None = None
    sector: str = ""
    confidence: float = 0
    sensitive: bool = False
    reason: str = ""
    # Phrase à afficher au client : ce qui a été fait, et quoi faire ensuite si besoin.
    message: str
    brand: ChampsMarque = ChampsMarque()
    suggested_missions: list[Mission]
    mode: Literal["demo", "reel"]


MISSIONS_GENERIQUES = [
    Mission(label="Être mieux trouvé sur Google", role_key="seo",
            brief="Analyse mon site et dis-moi quoi corriger en priorité pour apparaître plus haut sur Google."),
    Mission(label="Attirer de nouveaux clients", role_key="ads",
            brief="Prépare une petite campagne de publicité en ligne pour faire connaître mon activité près de chez moi."),
    Mission(label="Publier régulièrement sur les réseaux", role_key="social",
            brief="Prépare un mois de publications pour Facebook et Instagram, avec des idées de photos."),
    Mission(label="Écrire ma lettre d'information", role_key="content",
            brief="Rédige une lettre d'information pour mes clients avec nos nouveautés du mois."),
    Mission(label="Savoir ce que font mes concurrents", role_key="market_watch",
            brief="Regarde ce que proposent mes principaux concurrents et ce que je pourrais faire mieux."),
    Mission(label="Comprendre mes chiffres", role_key="reporting",
            brief="Explique-moi simplement mes chiffres de visites et de ventes, et ce que je devrais changer."),
]

# Mode démo : mots-clés par thème, en plus des secteurs du catalogue (racines pour couvrir les variantes).
MOTS_CLES = {
    "kitchen": ["boulang", "pâtiss", "patiss", "restaurant", "resto", "traiteur", "brasserie", "bistro", "pizz",
                "crêperie", "creperie", "chocolat", "fromag", "boucher", "charcut", "caviste",
                "salon de thé", "food truck", "épicerie fine", "gastronom", "gâteau", "viennoiser", "repas",
                "réserver une table", "plats"],
    "football": ["football", "foot", "club sportif", "fc", "stade", "futsal", "salle de sport", "fitness",
                 "coach sportif", "musculation", "crossfit", "sportif", "sport", "match", "licencié"],
}


def _present(mot: str, texte: str) -> bool:
    """Le mot-clé commence un mot du texte (« sport » compte dans « sportif », pas dans « transport »)."""
    return re.search(rf"(?<![a-z0-9à-ÿ]){re.escape(mot)}", texte) is not None

SECTEURS_GENERAUX = {"kitchen": "métiers de bouche", "football": "sport"}

MISSIONS_DEMO = {
    "kitchen": [
        Mission(label="Remplir mes tables en semaine", role_key="ads",
                brief="Prépare une publicité locale pour attirer du monde du lundi au jeudi midi et soir."),
        Mission(label="Répondre à mes avis Google", role_key="content",
                brief="Rédige des réponses chaleureuses à mes derniers avis Google, positifs comme négatifs."),
        Mission(label="Montrer mes produits sur Instagram", role_key="social",
                brief="Prépare deux semaines de publications Instagram avec des idées de photos de mes produits."),
        Mission(label="Être trouvé quand on cherche près de chez moi", role_key="seo",
                brief="Vérifie ma fiche Google et mon site pour que l'on me trouve dans mon quartier."),
        Mission(label="Voir ce que font les commerces voisins", role_key="market_watch",
                brief="Compare mes prix, mes horaires et mes offres avec ceux des établissements proches."),
    ],
    "football": [
        Mission(label="Trouver de nouveaux adhérents", role_key="ads",
                brief="Prépare une campagne pour la rentrée afin d'attirer de nouveaux licenciés près du club."),
        Mission(label="Annoncer nos prochains matchs", role_key="social",
                brief="Prépare les publications de la semaine pour annoncer nos matchs et les résultats."),
        Mission(label="Écrire la lettre aux adhérents", role_key="content",
                brief="Rédige la lettre du mois pour les adhérents et les parents : résultats, événements, rappels."),
        Mission(label="Être trouvé par les familles", role_key="seo",
                brief="Vérifie que notre site apparaît quand on cherche un club de sport dans notre ville."),
        Mission(label="Faire le bilan de la saison", role_key="reporting",
                brief="Fais le point sur nos adhésions, nos visites et nos réseaux, avec des conseils pour la suite."),
    ],
}

PROMPT_DETECTION = """Tu analyses le site web d'une entreprise pour personnaliser l'interface d'une agence marketing.

Lis la page fournie et détermine l'activité principale de l'entreprise.
Choisis le thème le plus adapté UNIQUEMENT parmi cette liste : {theme_catalog}
(chaque thème avec son id, sa description et les secteurs couverts).

Règles :
- Si l'activité relève d'un secteur sensible ({sensitive_sectors}), réponds "neutral" et mets "sensitive": true.
- Si aucun thème ne correspond clairement, réponds "neutral".
- N'invente jamais un thème hors de la liste.
- "confidence" reflète ta certitude sur le secteur (0 à 1). Un site vague ou multi-activités doit avoir une confiance basse.
- Pour les champs du profil de marque, ne déduis que ce qui est visible sur le site. Laisse null sinon.
- Propose 4 à 6 missions marketing utiles pour CETTE entreprise, formulées comme le dirait son gérant (sans jargon), chacune associée à une clé de rôle parmi : content, seo, ads, market_watch, social, reporting.

Réponds uniquement avec ce JSON :
{{
  "sector": "string, en français, 2 à 4 mots",
  "theme_id": "string, un id du catalogue",
  "confidence": 0.0,
  "sensitive": false,
  "reason": "une phrase expliquant le choix",
  "brand": {{
    "name": "string|null",
    "target": "string|null",
    "tone": "string|null"
  }},
  "suggested_missions": [
    {{ "label": "string, 3 à 8 mots", "role_key": "string", "brief": "string, 1 à 2 phrases" }}
  ]
}}"""


def consigne() -> str:
    catalogue = json.dumps(
        [{"id": t.id, "description": t.description, "sectors": t.sectors} for t in CATALOGUE.values()],
        ensure_ascii=False,
    )
    return PROMPT_DETECTION.format(theme_catalog=catalogue, sensitive_sectors=", ".join(SECTEURS_SENSIBLES))


def normaliser(url: str) -> str:
    url = url.strip()
    return url if re.match(r"^https?://", url, re.I) else f"https://{url}"


class SiteIllisible(Exception):
    """Le site ne répond pas ou renvoie une erreur."""


async def lire_page(url: str) -> tuple[str, str]:
    """Renvoie (titre, description) de la page, ou lève SiteIllisible."""
    try:
        # L'adresse vient du client : le serveur ne suit que des adresses publiques, redirections comprises.
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as http:
            lu = await telecharger(http, url, TAILLE_PAGE, tronquer=True)
    except (httpx.HTTPError, AdresseRefusee, UnicodeError) as e:
        raise SiteIllisible(str(e) or e.__class__.__name__) from e
    if lu is None:
        raise SiteIllisible("page refusée, introuvable ou trop de redirections")
    page = en_texte(lu[0])
    titre = re.search(r"<title[^>]*>(.*?)</title>", page, re.I | re.S)
    description = re.search(
        r"<meta[^>]+name=[\"']description[\"'][^>]+content=[\"']([^\"']*)", page, re.I
    ) or re.search(r"<meta[^>]+content=[\"']([^\"']*)[\"'][^>]+name=[\"']description[\"']", page, re.I)
    nettoyer = lambda m: html.unescape(re.sub(r"\s+", " ", m.group(1))).strip() if m else ""
    return nettoyer(titre), nettoyer(description)


def detection_demo(url: str, titre: str, description: str) -> Reponse:
    """Détection déterministe par mots-clés, pour le mode démo."""
    texte = f" {url} {titre} {description} ".lower()
    nom = re.split(r"\s+[|\-–—·:]\s+", titre)[0].strip() or None
    if est_sensible(texte):
        secteur = next(s for s in SECTEURS_SENSIBLES if s.lower() in texte)
        return Reponse(sector=secteur, theme_id=THEME_PAR_DEFAUT, confidence=0.8, sensitive=True,
                       reason=f"Le site évoque un secteur sensible ({secteur}).", brand=ChampsMarque(name=nom))
    scores = {
        theme_id: sum(_present(mot, texte) for mot in {*MOTS_CLES.get(theme_id, []), *(s.lower() for s in theme.sectors)})
        for theme_id, theme in CATALOGUE.items()
    }
    meilleur = max(scores, key=lambda t: (scores[t], t != THEME_PAR_DEFAUT))
    if scores[meilleur] == 0:
        return Reponse(sector="activité non identifiée", theme_id=THEME_PAR_DEFAUT, confidence=0.3,
                       reason="Aucun mot-clé d'activité reconnu sur la page.", brand=ChampsMarque(name=nom))
    # Sans secteur précis sur la page, un intitulé général plutôt qu'un secteur deviné.
    secteur = next(
        (s for s in CATALOGUE[meilleur].sectors if _present(s.lower(), texte)),
        SECTEURS_GENERAUX.get(meilleur, "activité non précisée"),
    )
    return Reponse(
        sector=secteur,
        theme_id=meilleur,
        confidence=0.85 if scores[meilleur] >= 2 else 0.65,
        reason=f"{scores[meilleur]} mot(s)-clé(s) d'activité reconnu(s) dans l'adresse, le titre ou la description.",
        brand=ChampsMarque(name=nom),
        suggested_missions=MISSIONS_DEMO.get(meilleur, []),
    )


async def detection_claude(url: str) -> Reponse:
    texte = await appeler_modele(consigne(), f"Site à analyser : {url}", outils=("web_fetch",), effort="low")
    objet = re.search(r"\{.*\}", texte, re.S)
    if not objet:
        raise ValueError(f"réponse sans JSON : {texte[:200]}")
    return Reponse.model_validate_json(objet.group(0))


def decider(reponse: Reponse, mode: Literal["demo", "reel"]) -> Detection:
    """Applique les règles de choix du thème à la réponse (de Claude ou de la démo)."""
    missions = (reponse.suggested_missions or MISSIONS_GENERIQUES)[:6]
    commun = dict(ok=True, sector=reponse.sector, confidence=reponse.confidence, reason=reponse.reason,
                  brand=reponse.brand, suggested_missions=missions, mode=mode)
    if reponse.sensitive or est_sensible(reponse.sector):
        return Detection(**commun, theme_id=THEME_PAR_DEFAUT, sensitive=True,
                         message=f"Activité détectée : {reponse.sector}. Nous gardons une présentation sobre.")
    detecte = reponse.theme_id if reponse.theme_id in CATALOGUE else THEME_PAR_DEFAUT
    if reponse.confidence < SEUIL_CONFIANCE:
        suggestion = detecte if detecte != THEME_PAR_DEFAUT else None
        conseil = f" Le thème « {CATALOGUE[suggestion].label} » pourrait vous convenir." if suggestion else ""
        return Detection(**commun, theme_id=THEME_PAR_DEFAUT, suggested_theme_id=suggestion,
                         message=f"Nous n'avons pas pu identifier votre activité avec certitude : présentation "
                                 f"standard appliquée.{conseil} Vous pouvez changer de thème à tout moment.")
    return Detection(**commun, theme_id=detecte,
                     message=f"Activité détectée : {reponse.sector}. Thème « {CATALOGUE[detecte].label} » appliqué. "
                             "Vous pouvez en changer à tout moment.")


def repli(message: str, mode: Literal["demo", "reel"]) -> Detection:
    return Detection(ok=False, theme_id=THEME_PAR_DEFAUT, message=message,
                     suggested_missions=MISSIONS_GENERIQUES, mode=mode)


async def detecter(url: str) -> Detection:
    """Détecte le secteur et le thème d'un site ; ne lève jamais d'exception."""
    mode: Literal["demo", "reel"] = "demo" if simule() else "reel"
    url = normaliser(url)
    try:
        titre, description = await lire_page(url)
    except SiteIllisible as e:
        log.info("Site illisible %s : %s", url, e)
        return repli("Votre site n'a pas pu être lu. Vérifiez l'adresse ou continuez sans : "
                     "la présentation standard est appliquée.", mode)
    if mode == "demo":
        return decider(detection_demo(url, titre, description), mode)
    try:
        return decider(await detection_claude(url), mode)
    except (ErreurDefinitive, ErreurTemporaire, ValueError, ValidationError) as e:
        log.warning("Détection du secteur impossible pour %s : %s", url, e)
        return repli("L'analyse de votre site n'a pas abouti pour le moment. La présentation standard est "
                     "appliquée ; vous pourrez relancer l'analyse plus tard.", mode)


def appliquer(marque, detection: Detection, site: str) -> list[str]:
    """Reporte une détection réussie sur le profil de marque ; renvoie les champs du profil remplis.

    Le thème n'est changé que si le client ne l'a pas choisi lui-même. Les champs du profil ne sont
    remplis que s'ils sont vides : ce que le client a saisi n'est jamais écrasé.
    """
    if not marque.theme_confirmed:
        marque.theme_id = detection.theme_id
    marque.detected_sector = detection.sector
    marque.missions_suggerees = [m.model_dump() for m in detection.suggested_missions]
    propositions = {
        "site": site,
        "nom": detection.brand.name,
        "cible": detection.brand.target,
        "ton": detection.brand.tone,
        # Un secteur incertain n'est pas recopié dans le profil.
        "secteur": detection.sector if detection.confidence >= SEUIL_CONFIANCE else None,
    }
    remplis = []
    for champ, valeur in propositions.items():
        if valeur and not (getattr(marque, champ) or "").strip():
            setattr(marque, champ, valeur.strip())
            remplis.append(champ)
    return remplis


def _cle_site(url: str) -> str:
    morceaux = urlsplit(normaliser(url).lower())
    hote = (morceaux.hostname or "").removeprefix("www.")
    return f"{hote}{morceaux.path.rstrip('/')}"


def meme_site(a: str, b: str) -> bool:
    """Même site, au protocole, au « www » et à la barre finale près."""
    return _cle_site(a) == _cle_site(b)


def remplacer(marque, detection: Detection, site: str) -> list[str]:
    """Le client a confirmé : son profil devient celui de ce nouveau site. Ce qui décrivait l'ancien est effacé."""
    marque.site = site
    marque.nom = (detection.brand.name or "").strip()
    marque.cible = (detection.brand.target or "").strip()
    marque.ton = (detection.brand.tone or "").strip()
    marque.secteur = detection.sector if detection.confidence >= SEUIL_CONFIANCE else ""
    marque.description = marque.concurrents = ""
    marque.presentation = {}
    marque.theme_id = detection.theme_id
    marque.theme_confirmed = False
    marque.detected_sector = detection.sector
    marque.missions_suggerees = [m.model_dump() for m in detection.suggested_missions]
    return [champ for champ in ("site", "nom", "cible", "ton", "secteur") if getattr(marque, champ)]
