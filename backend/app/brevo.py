"""Brevo : campagnes e-mail envoyées aux contacts du client, après son approbation.

Le client colle sa clé API Brevo (Paramètres > SMTP et API > Clés API) ; il choisit l'expéditeur et la liste
de contacts. Chaque campagne porte un lien de désinscription (obligatoire, RGPD) et ses statistiques
(délivrés, ouvertures, clics) sont relues chez Brevo.
"""
import html
import re
from datetime import datetime

import httpx

API = "https://api.brevo.com/v3"


class ErreurBrevo(Exception):
    """Message lisible par le client."""


async def appel(methode: str, chemin: str, cle: str, **options) -> dict:
    try:
        async with httpx.AsyncClient(timeout=30) as http:
            reponse = await http.request(methode, f"{API}{chemin}", headers={
                "api-key": cle, "accept": "application/json"}, **options)
    except httpx.HTTPError as e:
        raise ErreurBrevo("Brevo ne répond pas. Réessayez dans un instant.") from e
    if reponse.status_code == 401:
        raise ErreurBrevo("Cette clé API Brevo n'est pas valable : vérifiez-la, ou créez-en une nouvelle dans Brevo.")
    if reponse.status_code >= 400:
        try:
            message = reponse.json().get("message", "")
        except ValueError:
            message = ""
        raise ErreurBrevo(f"Brevo a refusé la demande{' : ' + message if message else ''}.")
    return reponse.json() if reponse.content else {}


async def compte(cle: str) -> str:
    """Nom du compte Brevo (vérifie la clé au passage)."""
    c = await appel("GET", "/account", cle)
    return c.get("companyName") or c.get("email") or "Compte Brevo"


async def options(cle: str) -> dict:
    """Expéditeurs validés et listes de contacts du compte."""
    expediteurs = (await appel("GET", "/senders", cle)).get("senders", [])
    listes = (await appel("GET", "/contacts/lists", cle, params={"limit": 50})).get("lists", [])
    return {
        "expediteurs": [{"id": str(e["id"]), "nom": e.get("name", ""), "email": e.get("email", "")}
                        for e in expediteurs if e.get("active", True)],
        "listes": [{"id": str(l["id"]), "nom": l.get("name", ""), "abonnes": l.get("uniqueSubscribers",
                                                                               l.get("totalSubscribers", 0))}
                   for l in listes],
    }


def _en_ligne(texte: str) -> str:
    """Gras, italique et liens Markdown, sur un texte déjà échappé."""
    texte = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", texte)
    texte = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<em>\1</em>", texte)
    return re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', texte)


def en_html(markdown: str, titre: str | None = None) -> str:
    """Corps d'e-mail simple et lisible partout, avec le lien de désinscription de Brevo."""
    blocs, liste = [], []

    def fermer_liste():
        if liste:
            blocs.append("<ul>" + "".join(f"<li>{e}</li>" for e in liste) + "</ul>")
            liste.clear()

    for paragraphe in re.split(r"\n\s*\n", markdown.strip()):
        for ligne in paragraphe.split("\n"):
            propre = _en_ligne(html.escape(ligne.strip()))
            if not propre:
                continue
            titre_md = re.match(r"^(#{1,3})\s+(.+)$", propre)
            puce = re.match(r"^[-*•]\s+(.+)$", propre)
            if puce:
                liste.append(puce.group(1))
                continue
            fermer_liste()
            if titre_md:
                niveau = min(len(titre_md.group(1)) + 1, 3)
                blocs.append(f"<h{niveau}>{titre_md.group(2)}</h{niveau}>")
            else:
                blocs.append(f"<p>{propre}</p>")
        fermer_liste()
    entete = f"<h1>{html.escape(titre)}</h1>" if titre else ""
    return (
        '<html><body style="font-family:Arial,sans-serif;line-height:1.6;color:#1f2937;max-width:600px;'
        f'margin:0 auto;padding:24px">{entete}{"".join(blocs)}'
        '<p style="margin-top:32px;font-size:12px;color:#6b7280">Vous recevez cet e-mail parce que vous êtes '
        'inscrit à nos actualités. <a href="{{ unsubscribe }}">Se désinscrire</a></p></body></html>'
    )


async def creer_campagne(cle: str, nom: str, objet: str, corps_html: str, expediteur: dict, liste_id: str,
                         quand: datetime | None) -> str:
    """Crée la campagne, puis l'envoie tout de suite ou la programme. Renvoie son identifiant."""
    corps = {"name": nom[:200], "subject": objet[:250], "sender": {"id": int(expediteur["id"])},
             "htmlContent": corps_html, "recipients": {"listIds": [int(liste_id)]}}
    if quand:
        corps["scheduledAt"] = quand.isoformat()
    campagne = await appel("POST", "/emailCampaigns", cle, json=corps)
    identifiant = str(campagne["id"])
    if not quand:
        await appel("POST", f"/emailCampaigns/{identifiant}/sendNow", cle)
    return identifiant


async def statistiques(cle: str, identifiant: str) -> dict:
    c = await appel("GET", f"/emailCampaigns/{identifiant}", cle, params={"statistics": "globalStats"})
    stats = (c.get("statistics") or {}).get("globalStats") or {}
    return {"statut": c.get("status", ""), "impressions": int(stats.get("delivered", 0)),
            "clics": int(stats.get("uniqueClicks", stats.get("clickers", 0))),
            "ouvertures": int(stats.get("uniqueViews", stats.get("viewed", 0)))}
