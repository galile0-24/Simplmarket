"""Identité visuelle d'un client, lue sur son site : son logo et sa couleur principale.

Le site est une adresse donnée par le client : le serveur ne suit que des adresses publiques (jamais son réseau
interne), limite ce qu'il télécharge, et réencode le logo en PNG. Si rien n'est trouvé, l'interface reste standard.
"""
import asyncio
import codecs
import colorsys
import io
import ipaddress
import json
import logging
import re
import socket
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx
from PIL import Image, UnidentifiedImageError

log = logging.getLogger(__name__)

PAGE_MAX = 1_500_000
IMAGE_MAX = 3_000_000
PIXELS_MAX = 16_000_000
COTE_LOGO = 256
MAX_REDIRECTIONS = 4
MAX_ESSAIS_LOGO = 6
DELAI_TOTAL = 25
CONTRASTE_MIN = 4.5
ENTETES = {"User-Agent": "Mozilla/5.0 (compatible; Simplmarket/1.0)"}
# Bleu par défaut de Bootstrap : présent sur d'innombrables sites, il ne dit rien de la marque.
COULEURS_GENERIQUES = {"#0d6efd", "#007bff"}
COULEUR_SOMBRE = "#18181b"


@dataclass
class Identite:
    logo: bytes | None = None
    couleur: str | None = None


class AdresseRefusee(Exception):
    """Adresse qui ne mène pas à un site public."""


# --- Téléchargement ----------------------------------------------------------------------------------------------


async def _verifier(url: str) -> None:
    morceaux = urlsplit(url)
    if morceaux.scheme not in ("http", "https") or not morceaux.hostname or morceaux.username or morceaux.password:
        raise AdresseRefusee(url)
    if morceaux.port not in (None, 80, 443):
        raise AdresseRefusee(url)
    try:
        adresses = await asyncio.get_running_loop().getaddrinfo(morceaux.hostname, None, type=socket.SOCK_STREAM)
    except OSError as e:
        raise AdresseRefusee(url) from e
    for *_, adresse in adresses:
        ip = ipaddress.ip_address(adresse[0].split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not ip.is_global:
            raise AdresseRefusee(url)


async def telecharger(
    http: httpx.AsyncClient, url: str, maximum: int, tronquer: bool = False
) -> tuple[bytes, str] | None:
    """Renvoie (contenu, adresse finale). Chaque redirection est vérifiée comme l'adresse de départ.

    Au-delà de `maximum` : abandon, ou début du contenu si `tronquer` (le haut d'une page HTML suffit).
    """
    for _ in range(MAX_REDIRECTIONS + 1):
        await _verifier(url)
        async with http.stream("GET", url, headers=ENTETES) as reponse:
            if reponse.is_redirect:
                url = urljoin(url, reponse.headers.get("location", ""))
                continue
            if reponse.status_code >= 400:
                return None
            contenu = bytearray()
            async for morceau in reponse.aiter_bytes():
                contenu += morceau
                if len(contenu) > maximum:
                    return (bytes(contenu[:maximum]), str(reponse.url)) if tronquer else None
            return bytes(contenu), str(reponse.url)
    return None


def en_texte(contenu: bytes) -> str:
    """UTF-8 (même coupé en plein caractère), sinon l'encodage des anciens sites français."""
    try:
        return codecs.getincrementaldecoder("utf-8")().decode(contenu)
    except UnicodeDecodeError:
        return contenu.decode("cp1252", "replace")


# --- Lecture de la page -------------------------------------------------------------------------------------------


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tactiles: list[tuple[int, str]] = []
        self.icones: list[tuple[int, str]] = []
        self.images_logo: list[str] = []
        self.couleur_theme = ""
        self.json_ld: list[str] = []
        self.styles: list[str] = []
        self._bloc: str | None = None
        self._entete = 0

    def handle_starttag(self, balise, attributs):
        a = {k.lower(): v or "" for k, v in attributs}
        if balise == "link" and a.get("href"):
            rel = a.get("rel", "").lower().split()
            taille = max((int(n) for n in re.findall(r"(\d+)x\d+", a.get("sizes", "").lower())), default=0)
            if "apple-touch-icon" in rel or "apple-touch-icon-precomposed" in rel:
                self.tactiles.append((taille or 180, a["href"]))
            elif "icon" in rel:
                self.icones.append((taille, a["href"]))
        elif balise == "meta":
            nom = (a.get("name") or a.get("property") or "").lower()
            if nom in ("theme-color", "msapplication-tilecolor") and not self.couleur_theme:
                self.couleur_theme = a.get("content", "")
        elif balise in ("header", "nav"):
            self._entete += 1
        elif balise == "img":
            source = a.get("src") or a.get("data-src")
            indices = " ".join((a.get("class", ""), a.get("id", ""), a.get("alt", ""), source or "")).lower()
            if source and "logo" in indices:
                # Le logo de l'en-tête passe avant ceux des partenaires, plus bas dans la page.
                self.images_logo.insert(len(self.images_logo) if not self._entete else 0, source)
        elif balise == "script" and "ld+json" in a.get("type", "").lower():
            self._bloc = "json"
            self.json_ld.append("")
        elif balise == "style":
            self._bloc = "style"
            self.styles.append("")

    def handle_endtag(self, balise):
        if balise in ("header", "nav") and self._entete:
            self._entete -= 1
        elif balise in ("script", "style"):
            self._bloc = None

    def handle_data(self, donnees):
        if self._bloc == "json":
            self.json_ld[-1] += donnees
        elif self._bloc == "style":
            self.styles[-1] += donnees


def _logos_json_ld(blocs: list[str]) -> list[str]:
    trouves: list[str] = []

    def parcourir(noeud) -> None:
        if isinstance(noeud, list):
            for n in noeud:
                parcourir(n)
        elif isinstance(noeud, dict):
            logo = noeud.get("logo")
            if isinstance(logo, str):
                trouves.append(logo)
            elif isinstance(logo, dict) and isinstance(logo.get("url"), str):
                trouves.append(logo["url"])
            for valeur in noeud.values():
                if isinstance(valeur, (list, dict)):
                    parcourir(valeur)

    for bloc in blocs:
        try:
            parcourir(json.loads(bloc))
        except ValueError:
            continue
    return trouves


def candidats(page: _Page, base: str) -> list[str]:
    """Du plus adapté à une pastille ronde au moins adapté : les icônes carrées d'abord."""
    grandes = [h for t, h in sorted(page.icones, reverse=True) if t >= 96]
    petites = [h for t, h in sorted(page.icones, reverse=True) if t < 96]
    ordre = [*(h for _, h in sorted(page.tactiles, reverse=True)), *grandes, *_logos_json_ld(page.json_ld),
             *page.images_logo, *petites, "/apple-touch-icon.png", "/favicon.ico"]
    urls: list[str] = []
    for h in ordre:
        url = urljoin(base, h.strip())
        chemin = urlsplit(url).path.lower()
        # SVG : du code, pas une image à réencoder sans risque.
        if url.startswith(("http://", "https://")) and not chemin.endswith(".svg") and url not in urls:
            urls.append(url)
    return urls


# --- Couleurs -----------------------------------------------------------------------------------------------------


def _lire_couleur(valeur: str) -> tuple[int, int, int] | None:
    valeur = valeur.strip().lower()
    if m := re.fullmatch(r"#([0-9a-f]{3})", valeur):
        return tuple(int(c * 2, 16) for c in m.group(1))  # type: ignore[return-value]
    if m := re.fullmatch(r"#([0-9a-f]{6})(?:[0-9a-f]{2})?", valeur):
        return tuple(int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    if m := re.fullmatch(r"rgba?\(\s*(\d{1,3})[\s,]+(\d{1,3})[\s,]+(\d{1,3}).*\)", valeur):
        rgb = tuple(int(c) for c in m.groups())
        return rgb if max(rgb) <= 255 else None  # type: ignore[return-value]
    return None


def _hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def _vive(rgb: tuple[int, int, int]) -> bool:
    _, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
    return s >= 0.25 and 0.15 <= v


def _luminance(rgb: tuple[int, int, int]) -> float:
    canaux = [c / 255 for c in rgb]
    r, g, b = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in canaux]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def lisible(rgb: tuple[int, int, int]) -> str:
    """Assombrit la couleur juste assez pour du texte blanc dessus, et pour elle-même en texte sur fond blanc."""
    for pas in range(21):
        essai = tuple(round(c * (1 - pas / 20)) for c in rgb)
        if 1.05 / (_luminance(essai) + 0.05) >= CONTRASTE_MIN:  # type: ignore[arg-type]
            return _hex(essai)  # type: ignore[arg-type]
    return COULEUR_SOMBRE


def couleur_du_logo(png: bytes) -> tuple[tuple[int, int, int] | None, bool]:
    """Renvoie (teinte dominante, le logo est-il sombre et sans couleur)."""
    with Image.open(io.BytesIO(png)) as image:
        pixels = list(image.convert("RGBA").resize((64, 64)).getdata())
    visibles = [p[:3] for p in pixels if p[3] >= 128 and min(p[:3]) < 235]
    if not visibles:
        return None, False
    groupes: dict[int, list[tuple[int, int, int]]] = {}
    for p in visibles:
        if _vive(p):
            teinte = colorsys.rgb_to_hsv(*(c / 255 for c in p))[0]
            groupes.setdefault(int(teinte * 12) % 12, []).append(p)
    vifs = sum(len(g) for g in groupes.values())
    if vifs < len(visibles) * 0.08:
        return None, sum(1 for p in visibles if max(p) < 90) > len(visibles) * 0.4
    groupe = max(groupes.values(), key=len)
    return tuple(sum(p[i] for p in groupe) // len(groupe) for i in range(3)), False  # type: ignore[return-value]


def _couleur_css(styles: list[str]) -> tuple[int, int, int] | None:
    motif = r"--(?:[\w-]*-)?(?:brand|primary)(?:-color)?\s*:\s*(#[0-9a-fA-F]{3,8})\b"
    for bloc in styles:
        for valeur in re.findall(motif, bloc):
            rgb = _lire_couleur(valeur)
            if rgb and _vive(rgb) and _hex(rgb) not in COULEURS_GENERIQUES:
                return rgb
    return None


def choisir_couleur(page: _Page, logo: bytes | None) -> str | None:
    """La couleur déclarée par le site, puis celle du logo, puis celle de ses styles."""
    declaree = _lire_couleur(page.couleur_theme)
    if declaree and _vive(declaree) and _hex(declaree) not in COULEURS_GENERIQUES:
        return lisible(declaree)
    du_logo, sombre = couleur_du_logo(logo) if logo else (None, False)
    if du_logo:
        return lisible(du_logo)
    if css := _couleur_css(page.styles):
        return lisible(css)
    return COULEUR_SOMBRE if sombre else None


# --- Logo ---------------------------------------------------------------------------------------------------------


def preparer_logo(octets: bytes) -> bytes | None:
    try:
        with Image.open(io.BytesIO(octets), formats=("PNG", "JPEG", "WEBP", "GIF", "ICO")) as source:
            if source.width * source.height > PIXELS_MAX or min(source.size) < 16:
                return None
            image = source.convert("RGBA")
            image.thumbnail((COTE_LOGO, COTE_LOGO), Image.Resampling.LANCZOS)
            sortie = io.BytesIO()
            image.save(sortie, "PNG", optimize=True)
            return sortie.getvalue()
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None


async def _extraire(url: str) -> Identite:
    async with httpx.AsyncClient(timeout=8, follow_redirects=False) as http:
        # Page refusée aux robots : on ne force pas, mais les icônes standard du site restent souvent accessibles.
        try:
            lu = await telecharger(http, url, PAGE_MAX, tronquer=True)
        except httpx.HTTPError:
            lu = None
        contenu, base = lu or (b"", url)
        page = _Page()
        try:
            page.feed(en_texte(contenu))
        except (AssertionError, ValueError):
            log.info("Page mal formée : %s", base)
        logo = None
        for adresse in candidats(page, base)[:MAX_ESSAIS_LOGO]:
            try:
                image = await telecharger(http, adresse, IMAGE_MAX)
            except (httpx.HTTPError, AdresseRefusee):
                continue
            if image and (logo := await asyncio.to_thread(preparer_logo, image[0])):
                break
        couleur = await asyncio.to_thread(choisir_couleur, page, logo)
        return Identite(logo, couleur)


async def extraire(url: str) -> Identite:
    """Ne lève jamais d'exception : un site illisible donne simplement une identité vide."""
    try:
        async with asyncio.timeout(DELAI_TOTAL):
            return await _extraire(url)
    except (httpx.HTTPError, AdresseRefusee, TimeoutError, UnicodeError) as e:
        log.info("Identité de %s non lue : %s", url, e)
        return Identite()
