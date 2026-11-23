"""Équipe de la semaine : chaque lundi, Claude la lit sur le web, puis TheSportsDB fournit les photos.

Source prioritaire : l'équipe de la semaine officielle de l'UEFA (observateurs techniques) pour la Ligue des
champions. Sans journée de Ligue des champions sur la période, Claude prend une équipe type des cinq grands
championnats publiée par un média sportif. Les onze joueurs et l'entraîneur prennent les cartes : gardien,
milieux et attaquants sur le terrain, défenseurs sur le banc des remplaçants, entraîneur à la place du coach.
"""
import asyncio
import json
import logging
import re
from datetime import date, timedelta
from urllib.parse import quote

import httpx
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from .config import settings
from .db import JoueurSemaine, Marque, Semaine
from .consommation import collecte, enregistrer as enregistrer_consommation
from .generation import ErreurDefinitive, ErreurTemporaire, appeler_principal

log = logging.getLogger(__name__)

# Places à pourvoir, avec les postes acceptés par ordre de préférence (G gardien, D défenseur, M milieu, A attaquant).
PLACES = [
    ("relecture", "G"),
    ("social", "AMD"),
    ("ads", "AMD"),
    ("seo", "AMD"),
    ("contenu", "MAD"),
    ("veille", "MDA"),
    ("reporting", "MDA"),
    ("banc_deepseek", "DMA"),
    ("banc_gemini", "DMA"),
    ("banc_openai", "DMA"),
]

# Recherche de photos : clé publique gratuite de TheSportsDB (30 requêtes par minute).
THESPORTSDB = "https://www.thesportsdb.com/api/v1/json/123/searchplayers.php"
PAUSE_PHOTOS = 2.5

CONSIGNE = (
    "Tu es documentaliste football. Tu cherches sur le web une équipe de la semaine publiée par une source "
    "fiable et tu la recopies fidèlement, sans rien inventer. Si une information manque, tu le dis dans le "
    "champ concerné plutôt que de deviner."
)


class ErreurSemaine(Exception):
    """Équipe introuvable ou réponse inexploitable."""


def active() -> bool:
    """L'équipe de la semaine demande une clé Claude (recherche web) ; sinon, l'équipe fixe reste en place."""
    r = settings()
    # Sans recherche web, l'équipe serait inventée : on garde alors l'équipe fixe.
    if r.generateur == "gemini":
        return r.equipe_semaine and bool(r.gemini_api_key) and r.recherche_web
    return r.equipe_semaine and bool(r.anthropic_api_key)


def periode(aujourdhui: date) -> tuple[date, date]:
    """La dernière semaine complète, du lundi au dimanche."""
    fin = aujourdhui - timedelta(days=aujourdhui.weekday() + 1)
    return fin - timedelta(days=6), fin


def _demande(debut: date, fin: date) -> str:
    return (
        f"Nous sommes le {date.today():%d/%m/%Y}. Trouve l'équipe de la semaine pour la période "
        f"du {debut:%d/%m/%Y} au {fin:%d/%m/%Y} :\n"
        "1. En priorité, l'« équipe de la semaine » officielle de l'UEFA pour la Ligue des champions "
        "(uefa.com), si une journée de Ligue des champions a eu lieu sur cette période.\n"
        "2. Sinon, une équipe type de la semaine des cinq grands championnats (Premier League, LaLiga, "
        "Serie A, Bundesliga, Ligue 1) publiée par un média sportif reconnu (L'Équipe, WhoScored, Sofascore…).\n"
        "Choisis aussi l'entraîneur de la semaine : celui du club le plus représenté dans cette équipe, ou "
        "l'auteur de la plus belle performance, et explique ton choix en une phrase.\n\n"
        "Réponds uniquement avec un objet JSON, sans texte autour :\n"
        '{"source": "nom de la source et de la journée", "url": "adresse de la page", '
        '"joueurs": [{"nom": "prénom et nom", "club": "club", "poste": "G | D | M | A"}], '
        '"entraineur": {"nom": "prénom et nom", "club": "club", "raison": "une phrase"}}\n'
        "La liste « joueurs » contient les onze joueurs de l'équipe publiée."
    )


def _lire(texte: str) -> dict:
    objet = re.search(r"\{.*\}", texte, re.S)
    if not objet:
        raise ErreurSemaine(f"Réponse sans JSON : {texte[:200]}")
    try:
        equipe = json.loads(objet.group(0))
    except ValueError as e:
        raise ErreurSemaine(f"JSON illisible : {e}") from e
    joueurs = [j for j in equipe.get("joueurs", []) if j.get("nom") and j.get("poste") in ("G", "D", "M", "A")]
    if len(joueurs) < len(PLACES) or not any(j["poste"] == "G" for j in joueurs):
        raise ErreurSemaine(f"Équipe incomplète ({len(joueurs)} joueurs exploitables)")
    if not (equipe.get("entraineur") or {}).get("nom"):
        raise ErreurSemaine("Entraîneur de la semaine manquant")
    equipe["joueurs"] = joueurs
    return equipe


def _placer(joueurs: list[dict]) -> dict[str, dict]:
    """Attribue chaque place au premier joueur libre du poste préféré, puis des postes suivants."""
    libres = list(joueurs)
    places = {}
    for role, postes in PLACES:
        for poste in postes:
            choisi = next((j for j in libres if j["poste"] == poste), None)
            if choisi:
                libres.remove(choisi)
                places[role] = choisi
                break
    return places


async def _photo(http: httpx.AsyncClient, nom: str) -> str:
    """Photo détourée (à défaut, portrait) du joueur ou de l'entraîneur ; chaîne vide si introuvable."""
    try:
        reponse = await http.get(f"{THESPORTSDB}?p={quote(nom)}")
        reponse.raise_for_status()
        resultats = reponse.json().get("player") or []
    except (httpx.HTTPError, ValueError):
        return ""
    finally:
        await asyncio.sleep(PAUSE_PHOTOS)
    trouve = next((r for r in resultats if r.get("strSport") == "Soccer"), None)
    return (trouve or {}).get("strCutout") or (trouve or {}).get("strThumb") or ""


async def importer(sessions: async_sessionmaker, forcer: bool = False, aujourdhui: date | None = None) -> None:
    """Lit et enregistre l'équipe de la dernière semaine complète (rien à faire si elle existe déjà)."""
    if not active():
        return
    debut, fin = periode(aujourdhui or date.today())
    async with sessions(info={"systeme": True}) as session:
        # L'équipe de la semaine n'habille que le thème football : inutile de la chercher si aucun client ne l'a.
        if not await session.scalar(select(Marque.espace_id).where(Marque.theme_id == "football").limit(1)):
            return
        semaine = await session.get(Semaine, fin)
        if semaine and semaine.statut == "pret" and not forcer:
            return
        semaine = await session.merge(Semaine(jusquau=fin, statut="en_cours", erreur=None))
        await session.commit()
        log.info("Recherche de l'équipe de la semaine du %s au %s", debut, fin)
        appels: list = []
        try:
            with collecte() as appels:
                texte = await appeler_principal(CONSIGNE, _demande(debut, fin), outils=("web_search", "web_fetch"))
            equipe = _lire(texte)
            places = _placer(equipe["joueurs"])
            coach = equipe["entraineur"]
            async with httpx.AsyncClient(timeout=20) as http:
                lignes = [
                    JoueurSemaine(
                        jusquau=fin, role=role, nom=j["nom"], club=j.get("club", ""), poste=j["poste"],
                        detail="", photo=await _photo(http, j["nom"]),
                    )
                    for role, j in places.items()
                ]
                lignes.append(
                    JoueurSemaine(
                        jusquau=fin, role="auto", nom=coach["nom"], club=coach.get("club", ""), poste="E",
                        detail=coach.get("raison", ""), photo=await _photo(http, coach["nom"]),
                    )
                )
        except (ErreurSemaine, ErreurDefinitive, ErreurTemporaire, KeyError, TypeError) as e:
            log.warning("Équipe de la semaine introuvable : %s", e)
            semaine.statut, semaine.erreur = "echec", str(e)[:500]
            await enregistrer_consommation(session, appels, "équipe de la semaine")
            await session.commit()
            return
        await session.execute(delete(JoueurSemaine).where(JoueurSemaine.jusquau == fin))
        session.add_all(lignes)
        semaine.statut = "pret"
        semaine.source = str(equipe.get("source", ""))[:300]
        semaine.url = str(equipe.get("url", ""))[:500]
        await enregistrer_consommation(session, appels, "équipe de la semaine")
        await session.commit()
