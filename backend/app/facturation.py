"""Facturation après usage : moyens de paiement enregistrés chez Stripe (carte, prélèvement SEPA), facture
mensuelle de la consommation non payée par un crédit prépayé, et alertes de budget.

Le client enregistre son moyen de paiement sur une page Stripe (Checkout en mode « setup ») : l'appli ne voit
jamais le numéro de carte ni l'IBAN. Le 1er du mois, le worker crée la facture du mois écoulé chez Stripe,
la finalise et la fait prélever ; sans moyen enregistré, Stripe l'envoie par e-mail avec un lien de paiement.
"""
import asyncio
import calendar
import logging
import smtplib
import uuid
from datetime import datetime, timezone
from email.message import EmailMessage

from sqlalchemy import func, select

from .config import settings
from .credits import ErreurPaiement, facturation_active, stripe
from .db import AlerteBudget, CompteFacturation, Consommation, Facture, Recharge, cle_espace, espace_de
from .generation import FOURNISSEURS

log = logging.getLogger(__name__)

# En dessous, pas de facture (Stripe refuse les montants trop petits et ce serait absurde pour le client).
MONTANT_MIN_FACTURE = 0.50


def periode_de(moment: datetime) -> str:
    return f"{moment.year:04d}-{moment.month:02d}"


def bornes(periode: str) -> tuple[datetime, datetime]:
    annee, mois = map(int, periode.split("-"))
    debut = datetime(annee, mois, 1, tzinfo=timezone.utc)
    fin = datetime(annee + (mois == 12), mois % 12 + 1, 1, tzinfo=timezone.utc)
    return debut, fin


def periode_precedente(moment: datetime) -> str:
    return periode_de(datetime(moment.year - (moment.month == 1), (moment.month - 2) % 12 + 1, 1))


async def compte(session) -> CompteFacturation:
    c = await session.get(CompteFacturation, cle_espace(session))
    if c is None:
        c = CompteFacturation(**cle_espace(session))
        session.add(c)
        await session.flush()
    return c


def _champs_client(c: CompteFacturation) -> dict:
    champs = {
        "name": c.raison_sociale, "email": c.email, "address[line1]": c.adresse,
        "address[postal_code]": c.code_postal, "address[city]": c.ville, "address[country]": c.pays or "FR",
        "preferred_locales[0]": "fr", "metadata[tva_intracom]": c.tva_intracom,
    }
    return {k: v for k, v in champs.items() if v}


async def client_stripe(session) -> str:
    """Identifiant du client Stripe de l'agence, créé au premier besoin."""
    c = await compte(session)
    if not c.stripe_client:
        cree = await stripe("POST", "customers", _champs_client(c), idempotence=f"client-{uuid.uuid4()}")
        c.stripe_client = cree["id"]
        await session.commit()
    return c.stripe_client


async def enregistrer_compte(session, champs: dict) -> CompteFacturation:
    c = await compte(session)
    for cle, valeur in champs.items():
        setattr(c, cle, valeur.strip() if isinstance(valeur, str) else valeur)
    if c.stripe_client and facturation_active():
        await stripe("POST", f"customers/{c.stripe_client}", _champs_client(c))
    await session.commit()
    return c


# ---------------------------------------------------------------------------
# Moyens de paiement
# ---------------------------------------------------------------------------

MARQUES_CARTES = {
    "visa": "Visa", "mastercard": "Mastercard", "amex": "American Express", "cartes_bancaires": "CB",
    "discover": "Discover", "jcb": "JCB", "diners": "Diners Club", "unionpay": "UnionPay",
}


async def page_ajout_moyen(session, type_moyen: str | None = None) -> str:
    """Page Stripe où le client enregistre une carte ou un mandat de prélèvement SEPA (ou au choix)."""
    if not facturation_active():
        raise ErreurPaiement("La facturation n'est pas encore activée (clé Stripe absente).")
    client = await client_stripe(session)
    interface = settings().url_interface
    page = await stripe("POST", "checkout/sessions", {
        "mode": "setup",
        "customer": client,
        "currency": "eur",
        **({"payment_method_types[0]": "card"} if type_moyen == "carte" else
           {"payment_method_types[0]": "sepa_debit"} if type_moyen == "sepa" else
           {"payment_method_types[0]": "card", "payment_method_types[1]": "sepa_debit"}),
        "success_url": f"{interface}/?paiement=ok&session_id={{CHECKOUT_SESSION_ID}}",
        "cancel_url": f"{interface}/?paiement=annule",
    })
    return page["url"]


async def confirmer_moyen(session, stripe_session: str) -> str | None:
    """Au retour (ou par le webhook) : le nouveau moyen devient celui par défaut s'il n'y en avait pas."""
    page = await stripe("GET", f"checkout/sessions/{stripe_session}", params={"expand[]": "setup_intent"})
    intention = page.get("setup_intent") or {}
    moyen = intention.get("payment_method") if isinstance(intention, dict) else None
    if page.get("mode") != "setup" or not moyen or intention.get("status") != "succeeded":
        return None
    c = await compte(session)
    if page.get("customer") != c.stripe_client:
        return None
    if not c.moyen_defaut:
        await definir_defaut(session, moyen)
    return moyen


async def moyens(session) -> list[dict]:
    c = await session.get(CompteFacturation, cle_espace(session))
    if not facturation_active() or not c or not c.stripe_client:
        return []
    liste = await stripe("GET", f"customers/{c.stripe_client}/payment_methods", params={"limit": 20})
    sortie = []
    for m in liste.get("data", []):
        if m["type"] == "card":
            carte = m["card"]
            marque = (carte.get("display_brand") or carte["brand"]).lower()
            maintenant = datetime.now(timezone.utc)
            sortie.append(dict(id=m["id"], type="carte", libelle=MARQUES_CARTES.get(marque, marque.title()),
                               derniers=carte["last4"],
                               expiration=f"{carte['exp_month']:02d}/{carte['exp_year'] % 100:02d}",
                               expiree=(carte["exp_year"], carte["exp_month"]) < (maintenant.year, maintenant.month)))
        elif m["type"] == "sepa_debit":
            sepa = m["sepa_debit"]
            sortie.append(dict(id=m["id"], type="sepa", libelle="Prélèvement SEPA",
                               derniers=sepa["last4"], expiration=None, expiree=False,
                               pays=sepa.get("country") or ""))
        else:
            continue
        sortie[-1]["defaut"] = m["id"] == c.moyen_defaut
    return sortie


async def definir_defaut(session, moyen: str) -> None:
    c = await compte(session)
    await stripe("POST", f"customers/{c.stripe_client}", {"invoice_settings[default_payment_method]": moyen})
    c.moyen_defaut = moyen
    await session.commit()


async def retirer(session, moyen: str) -> None:
    c = await compte(session)
    await stripe("POST", f"payment_methods/{moyen}/detach")
    if c.moyen_defaut == moyen:
        # Un autre moyen enregistré prend le relais ; sinon, retour aux seuls crédits prépayés.
        restants = [m for m in await moyens(session) if m["id"] != moyen]
        if restants:
            await definir_defaut(session, restants[0]["id"])
        else:
            c.moyen_defaut = None
    await session.commit()


# ---------------------------------------------------------------------------
# Consommation du mois et facture mensuelle
# ---------------------------------------------------------------------------

async def consommation_du_mois(session, periode: str) -> dict:
    debut, fin = bornes(periode)
    dans_le_mois = (Consommation.cree_le >= debut, Consommation.cree_le < fin, Consommation.facture_eur.is_not(None))
    lignes = (await session.execute(
        select(Consommation.fournisseur, Consommation.source, Consommation.paye_par,
               func.sum(Consommation.facture_eur), func.count())
        .where(*dans_le_mois).group_by(Consommation.fournisseur, Consommation.source, Consommation.paye_par)
    )).all()
    total = sum(l[3] for l in lignes)
    par_modele: dict[str, float] = {}
    par_service: dict[str, float] = {}
    a_facturer: dict[str, list[float]] = {}
    for fournisseur, source, paye_par, montant, appels in lignes:
        par_modele[fournisseur] = par_modele.get(fournisseur, 0) + montant
        par_service[source] = par_service.get(source, 0) + montant
        if paye_par == "facture":
            cumul = a_facturer.setdefault(fournisseur, [0.0, 0])
            cumul[0] += montant
            cumul[1] += appels
    maintenant = datetime.now(timezone.utc)
    jours = calendar.monthrange(debut.year, debut.month)[1]
    ecoules = jours if maintenant >= fin else max((maintenant - debut).total_seconds() / 86400, 1)
    facture = sum(m for m, _ in a_facturer.values())
    return dict(
        periode=periode, total_eur=total, credit_eur=total - facture, facture_eur=facture,
        projection_eur=total / ecoules * jours, jours_ecoules=min(int(ecoules), jours), jours_mois=jours,
        par_modele=par_modele, par_service=par_service,
        lignes_facture=[dict(fournisseur=f, nom=FOURNISSEURS.get(f, f), montant_ht=round(m, 2), appels=n)
                        for f, (m, n) in sorted(a_facturer.items())],
    )


async def taux_tva(session) -> str:
    c = await compte(session)
    if not c.taux_tva_stripe:
        taux = await stripe("POST", "tax_rates", {
            "display_name": "TVA", "percentage": f"{settings().tva * 100:g}", "inclusive": "false",
            "country": "FR", "jurisdiction": "FR",
        }, idempotence=f"tva-{espace_de(session)}-{settings().tva}")
        c.taux_tva_stripe = taux["id"]
        await session.commit()
    return c.taux_tva_stripe


async def facturer_mois(session, periode: str) -> Facture | None:
    """Crée, finalise et fait prélever la facture d'un mois écoulé (une seule fois par mois)."""
    if not facturation_active():
        return None
    existante = await session.scalar(select(Facture).where(Facture.periode == periode))
    if existante is not None:
        return existante
    conso = await consommation_du_mois(session, periode)
    lignes = [l for l in conso["lignes_facture"] if l["montant_ht"] > 0]
    ht = round(sum(l["montant_ht"] for l in lignes), 2)
    if ht < MONTANT_MIN_FACTURE:
        log.info("Facture %s : %.2f € à facturer, rien n'est émis", periode, ht)
        return None
    c = await compte(session)
    client = await client_stripe(session)
    tva = await taux_tva(session)
    annee, mois = map(int, periode.split("-"))
    nom_mois = datetime(annee, mois, 1).strftime("%m/%Y")
    for l in lignes:
        await stripe("POST", "invoiceitems", {
            "customer": client, "currency": "eur", "amount": str(round(l["montant_ht"] * 100)),
            "description": f"Missions {nom_mois} : modèle {l['nom']} ({l['appels']} appels)",
            "tax_rates[0]": tva, "metadata[periode]": periode,
        }, idempotence=f"ligne-{client}-{periode}-{l['fournisseur']}")
    prelevement = bool(c.moyen_defaut)
    champs = {
        "customer": client, "currency": "eur", "auto_advance": "true",
        "pending_invoice_items_behavior": "include",
        "collection_method": "charge_automatically" if prelevement else "send_invoice",
        "description": f"Consommation Simplmarket de {nom_mois} (hors crédits prépayés)",
        "metadata[periode]": periode,
    }
    if not prelevement:
        champs["days_until_due"] = str(settings().delai_paiement_jours)
    if c.tva_intracom:
        champs |= {"custom_fields[0][name]": "N° TVA intracom.", "custom_fields[0][value]": c.tva_intracom}
    brouillon = await stripe("POST", "invoices", champs, idempotence=f"facture-{client}-{periode}")
    finale = await stripe("POST", f"invoices/{brouillon['id']}/finalize", idempotence=f"finaliser-{client}-{periode}")
    facture = Facture(
        periode=periode, numero=finale.get("number") or "", montant_ht=ht, statut="a_payer",
        tva=round(ht * settings().tva, 2),
        # Le total calculé par Stripe fait foi (arrondis de TVA ligne par ligne).
        montant_ttc=(finale.get("total") or 0) / 100 or round(ht * (1 + settings().tva), 2),
        lignes=lignes, stripe_facture=finale["id"], lien=finale.get("hosted_invoice_url") or "",
        pdf=finale.get("invoice_pdf") or "",
    )
    session.add(facture)
    await session.commit()
    try:
        if prelevement:
            payee = await stripe("POST", f"invoices/{finale['id']}/pay", idempotence=f"payer-{client}-{periode}")
            if payee.get("status") == "paid":
                facture.statut, facture.payee_le = "payee", datetime.now(timezone.utc)
        else:
            await stripe("POST", f"invoices/{finale['id']}/send", idempotence=f"envoyer-{client}-{periode}")
    except ErreurPaiement as e:
        # Carte refusée, mandat SEPA en attente… Stripe relance ; le webhook mettra le statut à jour.
        facture.statut, facture.erreur = "echec", str(e)
    await session.commit()
    return facture


async def evenement_stripe(session, evenement: dict) -> None:
    """Webhook : moyen enregistré, facture payée ou impayée, facture d'une recharge."""
    objet = evenement.get("data", {}).get("object", {})
    genre = evenement.get("type")
    if genre == "checkout.session.completed" and objet.get("mode") == "setup":
        # Session système : le client Stripe désigne l'espace.
        c = await session.scalar(select(CompteFacturation).where(CompteFacturation.stripe_client == objet.get("customer")))
        if c is None:
            return
        session.info["espace"] = c.espace_id
        await confirmer_moyen(session, objet["id"])
    elif genre in ("invoice.paid", "invoice.payment_failed"):
        facture = await session.scalar(select(Facture).where(Facture.stripe_facture == objet.get("id")))
        if facture:
            if genre == "invoice.paid":
                facture.statut, facture.payee_le, facture.erreur = "payee", datetime.now(timezone.utc), None
            else:
                facture.statut = "echec"
                facture.erreur = "Le prélèvement a été refusé : vérifiez votre moyen de paiement."
            await session.commit()
    if genre == "checkout.session.completed" and objet.get("invoice") and (objet.get("metadata") or {}).get("recharge_id"):
        recharge = await session.get(Recharge, uuid.UUID(objet["metadata"]["recharge_id"]))
        if recharge and not recharge.facture_pdf:
            facture = await stripe("GET", f"invoices/{objet['invoice']}")
            recharge.facture_pdf = facture.get("invoice_pdf") or facture.get("hosted_invoice_url")
            await session.commit()


# ---------------------------------------------------------------------------
# Alertes de budget
# ---------------------------------------------------------------------------

def _envoyer_email(destinataire: str, sujet: str, texte: str) -> None:
    r = settings()
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = r.smtp_expediteur or r.smtp_utilisateur, destinataire, sujet
    message.set_content(texte)
    with smtplib.SMTP(r.smtp_hote, r.smtp_port, timeout=20) as smtp:
        smtp.starttls()
        if r.smtp_utilisateur:
            smtp.login(r.smtp_utilisateur, r.smtp_mot_de_passe)
        smtp.send_message(message)


async def verifier_alertes(session, maintenant: datetime | None = None) -> list[AlerteBudget]:
    """Déclenche, une fois par mois, chaque seuil franchi par la dépense du mois en cours."""
    maintenant = maintenant or datetime.now(timezone.utc)
    periode = periode_de(maintenant)
    alertes = (await session.scalars(select(AlerteBudget).order_by(AlerteBudget.seuil_eur))).all()
    a_verifier = [a for a in alertes if a.periode_declenchee != periode]
    if not a_verifier:
        return []
    depense = (await consommation_du_mois(session, periode))["total_eur"]
    declenchees = [a for a in a_verifier if depense >= a.seuil_eur]
    c = await session.get(CompteFacturation, cle_espace(session))
    r = settings()
    for a in declenchees:
        a.periode_declenchee, a.declenchee_le = periode, maintenant
        if a.par_email and r.smtp_hote and c and c.email:
            try:
                await asyncio.to_thread(
                    _envoyer_email, c.email, f"Simplmarket : {a.seuil_eur:g} € dépensés ce mois-ci",
                    f"Bonjour,\n\nLa dépense d'IA de ce mois a atteint {depense:.2f} €, au-delà de votre alerte "
                    f"à {a.seuil_eur:g} €.\nRetrouvez le détail dans l'onglet Facturation.\n",
                )
            except (OSError, smtplib.SMTPException) as e:
                log.warning("Alerte de budget non envoyée par e-mail : %s", e)
    await session.commit()
    return declenchees
