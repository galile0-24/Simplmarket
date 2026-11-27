"""Base PostgreSQL : les tâches confiées aux agents, le profil de marque et la roadmap de chaque agent."""
import asyncio
import logging
import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Index, String, Text, UniqueConstraint, event, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import Select
from sqlalchemy.sql.util import find_tables
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, ORMExecuteState, Session, mapped_column, with_loader_criteria

from .agents import AGENTS
from .config import settings

log = logging.getLogger(__name__)

STATUTS_FINAUX = ("termine", "echec")


class Base(DeclarativeBase):
    pass


# ---------------------------------------------------------------------------
# Comptes et isolation des clients
#
# Chaque client a son espace. Toute table qui contient des données d'un client hérite de Locataire : ses
# requêtes ORM (lecture, mise à jour, suppression) sont filtrées automatiquement sur l'espace de la session,
# et les nouvelles lignes reçoivent cet espace. Une session sans espace qui touche une de ces tables lève
# une erreur, sauf si elle est marquée « systeme » (tâches planifiées, webhook Stripe).
# ---------------------------------------------------------------------------

# Espace qui reçoit les données créées avant l'arrivée des comptes ; le premier compte inscrit le reprend.
ESPACE_HISTORIQUE = uuid.UUID("00000000-0000-0000-0000-000000000001")


class Espace(Base):
    """Un client (une entreprise) : toutes ses données portent son identifiant."""

    __tablename__ = "espaces"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    nom: Mapped[str] = mapped_column(Text, default="")
    # Ancienne formule d'abonnement : n'est plus utilisée (remplacée par le budget mensuel de la marque).
    formule: Mapped[str] = mapped_column(Text, default="essentiel", server_default="essentiel")
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Utilisateur(Base):
    __tablename__ = "utilisateurs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Toujours en minuscules.
    email: Mapped[str] = mapped_column(Text, unique=True)
    # scrypt$n$r$p$sel$empreinte (voir auth.py) : le mot de passe n'est jamais stocké.
    mot_de_passe: Mapped[str] = mapped_column(Text)
    espace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("espaces.id", ondelete="CASCADE"), index=True)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class IdentiteExterne(Base):
    """Un compte Google, Microsoft ou Apple relié à un utilisateur (connexion sans mot de passe)."""

    __tablename__ = "identites_externes"

    fournisseur: Mapped[str] = mapped_column(String(20), primary_key=True)
    # Identifiant stable du compte chez le fournisseur (« sub » du jeton d'identité).
    sujet: Mapped[str] = mapped_column(String(255), primary_key=True)
    utilisateur_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("utilisateurs.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(Text, default="")
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SessionConnexion(Base):
    """Une connexion ouverte : seule l'empreinte SHA-256 du jeton du cookie est gardée."""

    __tablename__ = "sessions_connexion"

    empreinte: Mapped[str] = mapped_column(String(64), primary_key=True)
    utilisateur_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("utilisateurs.id", ondelete="CASCADE"), index=True)
    expire_le: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Locataire:
    """Données d'un client : filtrées sur l'espace de la session."""

    espace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("espaces.id", ondelete="CASCADE"), index=True)


class AccesSansEspace(RuntimeError):
    """Requête sur des données de client depuis une session qui ne sait pas de quel client il s'agit."""


def espace_de(session) -> uuid.UUID | None:
    return (getattr(session, "info", None) or {}).get("espace")


def cle_espace(session, **cle) -> dict:
    """Clé primaire d'une ligne de l'espace courant, pour session.get (ex. Credit : fournisseur)."""
    espace = espace_de(session)
    if espace is None:
        raise AccesSansEspace("Aucun espace client pour cette session")
    return {"espace_id": espace, **cle}


def _tables_locataires() -> set:
    return {m.local_table for m in Base.registry.mappers if issubclass(m.class_, Locataire)}


def restreindre(requete, espace: uuid.UUID):
    """Ajoute « espace_id = espace » pour chaque table client de la requête.

    with_loader_criteria couvre les entités ORM (et leurs alias) ; le second filtre couvre les tables que
    l'ORM ne voit pas comme entités, par exemple select(func.count()).where(Job.statut == ...).
    """
    requete = requete.options(
        with_loader_criteria(Locataire, lambda cls: cls.espace_id == espace, include_aliases=True)
    )
    clients = _tables_locataires()
    if isinstance(requete, Select):
        for source in requete.get_final_froms():
            for table in find_tables(source, include_joins=True):
                if table in clients:
                    requete = requete.where(table.c.espace_id == espace)
    return requete


def touche_locataire(requete) -> bool:
    """La requête lit ou modifie-t-elle une table client (y compris dans un WHERE ou une sous-requête) ?"""
    clients = _tables_locataires()
    cible = getattr(requete, "table", None)
    return cible in clients or any(t in clients for t in find_tables(requete, check_columns=True, include_joins=True))


@event.listens_for(Session, "do_orm_execute")
def _filtrer_par_espace(etat: ORMExecuteState) -> None:
    if etat.is_column_load or etat.is_relationship_load:
        return
    if not touche_locataire(etat.statement):
        return
    espace = etat.session.info.get("espace")
    if espace is None:
        if etat.session.info.get("systeme"):
            return
        raise AccesSansEspace("Requête sur des données client sans espace")
    etat.statement = restreindre(etat.statement, espace)


@event.listens_for(Session, "before_flush")
def _poser_espace(session: Session, contexte, instances) -> None:
    espace = session.info.get("espace")
    for objet in session.new:
        if not isinstance(objet, Locataire):
            continue
        if objet.espace_id is None:
            objet.espace_id = espace
        elif espace is not None and objet.espace_id != espace:
            raise AccesSansEspace("Écriture dans l'espace d'un autre client")


class Job(Locataire, Base):
    """Une demande de l'utilisateur, traitée par le graphe d'agents (superviseur -> agent -> relecture)."""

    __tablename__ = "jobs"
    # Récupère les valeurs calculées par PostgreSQL (dates) dès l'écriture, sans relecture.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Les demandes successives d'un même fil de discussion partagent cet identifiant.
    conversation_id: Mapped[uuid.UUID] = mapped_column(index=True, default=uuid.uuid4)
    demande: Mapped[str] = mapped_column(Text)
    # « auto » tant que le superviseur n'a pas choisi, puis la clé de l'agent (seo, contenu…).
    agent: Mapped[str] = mapped_column(String(20), default="auto")
    # « chat » (interface) ou « charge » (test de charge, absent de la liste des conversations).
    origine: Mapped[str] = mapped_column(String(10), default="chat")
    # Profil de marque figé au moment de la demande : les agents s'en servent comme contexte.
    contexte: Mapped[str] = mapped_column(Text, default="")
    # en_attente -> en_cours -> termine | echec
    statut: Mapped[str] = mapped_column(String(20), default="en_attente", index=True)
    # Une entrée par étape terminée : {nom, pod, debut, fin, sortie}.
    # C'est le point de reprise : un worker qui reprend la tâche saute les étapes déjà faites.
    etapes: Mapped[list] = mapped_column(JSONB, default=list)
    resultat: Mapped[str | None] = mapped_column(Text)
    erreur: Mapped[str | None] = mapped_column(Text)
    # Validation humaine du livrable avant diffusion.
    approuve: Mapped[bool] = mapped_column(default=False)
    # Aperçu des publications tirées du livrable ({publications: [...]}), calculé à la première demande.
    apercu: Mapped[dict | None] = mapped_column(JSONB)
    pod_api: Mapped[str] = mapped_column(String(255))
    tentatives: Mapped[int] = mapped_column(default=0)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    maj_le: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


# Rubriques facultatives de la présentation de l'entreprise, telles que les agents les lisent.
PRESENTATION = {
    "histoire": "Histoire et valeurs",
    "offres": "Produits ou services phares",
    "zone": "Zone géographique et horaires",
    "atouts": "Points forts et chiffres clés",
    "a_eviter": "À éviter dans les contenus",
}


class Marque(Locataire, Base):
    """Profil de la marque (une ligne par espace), injecté dans le contexte de chaque agent."""

    __tablename__ = "marque"

    espace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("espaces.id", ondelete="CASCADE"), primary_key=True)
    nom: Mapped[str] = mapped_column(Text, default="")
    site: Mapped[str] = mapped_column(Text, default="")
    secteur: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[str] = mapped_column(Text, default="")
    cible: Mapped[str] = mapped_column(Text, default="")
    ton: Mapped[str] = mapped_column(Text, default="")
    concurrents: Mapped[str] = mapped_column(Text, default="")
    # Présentation facultative, décrite par le client : {histoire, offres, zone, atouts, a_eviter}.
    presentation: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    # Habillage des agents (couche de présentation, sans effet sur leur travail ni sur en_texte).
    # Le thème appartient au profil du client : une agence qui gère plusieurs clients aura un thème par client.
    theme_id: Mapped[str] = mapped_column(Text, default="neutral", server_default="neutral")
    detected_sector: Mapped[str] = mapped_column(Text, default="", server_default="")
    # Vrai quand le client a choisi son thème lui-même : une nouvelle détection ne le change plus.
    theme_confirmed: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    # Missions proposées par la détection : [{label, role_key, brief}].
    missions_suggerees: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))
    # Identité visuelle lue sur le site (présentation seulement) : logo dans le stockage, couleur, site déjà lu.
    logo_cle: Mapped[str | None] = mapped_column(Text)
    couleur: Mapped[str | None] = mapped_column(String(7))
    identite_site: Mapped[str | None] = mapped_column(Text)
    # Publication automatique : {"actif": bool, "reseaux": [...]} ; l'expert publie dès que le client approuve.
    publication_auto: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    # Enveloppe publicitaire du mois, fixée par le client. Simplmarket la suit ; la dépense est payée à la régie.
    budget_pub_mensuel_eur: Mapped[float] = mapped_column(default=0, server_default=text("0"))
    # Part IA du budget mensuel (0 : pas encore fixée, une petite enveloppe de sécurité s'applique).
    budget_ia_mensuel_eur: Mapped[float] = mapped_column(default=0, server_default=text("0"))

    def en_texte(self) -> str:
        champs = {
            "Marque": self.nom,
            "Site": self.site,
            "Secteur": self.secteur,
            "Description": self.description,
            "Cible": self.cible,
            "Ton de la marque": self.ton,
            "Concurrents": self.concurrents,
        }
        details = self.presentation or {}
        for cle, nom in PRESENTATION.items():
            champs[nom] = details.get(cle) or ""
        return "\n".join(f"{nom} : {valeur.strip()}" for nom, valeur in champs.items() if (valeur or "").strip())


class Objectif(Locataire, Base):
    """Un objectif de la roadmap d'un agent : ce qu'il doit faire, et où il en est."""

    __tablename__ = "objectifs"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    agent: Mapped[str] = mapped_column(String(20), index=True)
    titre: Mapped[str] = mapped_column(Text)
    # a_faire -> en_cours -> fait
    statut: Mapped[str] = mapped_column(String(20), default="a_faire")
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Affectation(Locataire, Base):
    """Le modèle (l'API) qui joue un joueur : Claude par défaut, ou DeepSeek, Gemini, GPT."""

    __tablename__ = "affectations"

    espace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("espaces.id", ondelete="CASCADE"), primary_key=True)
    # Clé d'un agent, « auto » (entraîneur) ou « relecture » (gardien).
    agent: Mapped[str] = mapped_column(String(20), primary_key=True)
    # claude, deepseek, gemini ou openai
    modele: Mapped[str] = mapped_column(String(20), default="claude")


class Benchmark(Base):
    """Les benchmarks du modèle d'un fournisseur (Artificial Analysis), notés comme des attributs de carte."""

    __tablename__ = "benchmarks"

    fournisseur: Mapped[str] = mapped_column(String(20), primary_key=True)
    # {nom, slug, note, attributs: [{cle, libelle, valeur, detail}]} ; null si le modèle est introuvable.
    donnees: Mapped[dict | None] = mapped_column(JSONB)
    maj_le: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ConnexionGoogle(Locataire, Base):
    """Le compte Google connecté (une ligne par espace) : Search Console et Google Ads."""

    __tablename__ = "connexion_google"

    espace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("espaces.id", ondelete="CASCADE"), primary_key=True)
    # Jeton de rafraîchissement OAuth : donne accès au compte tant qu'il n'est pas révoqué.
    jeton: Mapped[str] = mapped_column(Text)
    email: Mapped[str] = mapped_column(Text, default="")
    # Propriété Search Console analysée par l'agent SEO (ex. « sc-domain:exemple.fr »).
    site_search_console: Mapped[str] = mapped_column(Text, default="")
    maj_le: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Proposition(Locataire, Base):
    """Une action proposée d'elle-même par un expert pour la semaine ; rien ne part sans l'accord du client."""

    __tablename__ = "propositions"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Rôle existant (social, ads, seo, contenu…).
    expert: Mapped[str] = mapped_column(String(20))
    titre: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, default="")
    # 1 = la plus haute.
    priorite: Mapped[int] = mapped_column(default=3)
    # publication, campagne_sponsorisee, article ou reglage.
    type: Mapped[str] = mapped_column(String(30))
    # Le contenu proposé, sous la forme d'une publication de l'aperçu (texte, plateforme, hashtags…).
    contenu: Mapped[dict] = mapped_column(JSONB, default=dict)
    budget_propose: Mapped[float | None] = mapped_column()
    duree_proposee: Mapped[int | None] = mapped_column()
    # proposee -> modifiee -> approuvee | refusee -> appliquee
    statut: Mapped[str] = mapped_column(String(20), default="proposee", index=True)
    # Lundi de la semaine concernée.
    semaine: Mapped[date] = mapped_column(Date, index=True)
    # Budget retiré de l'enveloppe du mois à l'approbation.
    budget_reserve: Mapped[float] = mapped_column(default=0)
    reserve_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Photo fournie par le client pour cette proposition (post, publicité). Vidéo : avec la future médiathèque.
    media_id: Mapped[uuid.UUID | None] = mapped_column()
    # Mission créée à l'approbation (fiche de l'expert) et compte rendu de la mise en œuvre.
    job_id: Mapped[uuid.UUID | None] = mapped_column()
    resultat: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class MouvementPortefeuille(Locataire, Base):
    """Un versement saisi à la main dans le portefeuille du client, ou une dépense ajoutée à la main.

    Les dépenses d'IA (consommation) et de publicité des campagnes créées par Simplmarket (relevées chez la
    régie) sont calculées, pas enregistrées ici.
    """

    __tablename__ = "mouvements_portefeuille"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # versement ou depense
    type: Mapped[str] = mapped_column(String(20))
    # Pour une dépense : ia, pub ou autre.
    categorie: Mapped[str | None] = mapped_column(String(20))
    montant: Mapped[float] = mapped_column()
    libelle: Mapped[str] = mapped_column(Text, default="")
    jour: Mapped[date] = mapped_column(Date, index=True)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CampagneAds(Locataire, Base):
    """Une campagne publicitaire (Google, Meta ou LinkedIn) créée en pause à partir d'un plan approuvé."""

    __tablename__ = "campagnes_ads"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(index=True)
    # google, meta ou linkedin
    plateforme: Mapped[str] = mapped_column(String(20), default="google", server_default="google")
    nom: Mapped[str] = mapped_column(Text)
    # Identifiant de la campagne chez la régie (ressource Google Ads, id Meta, URN LinkedIn).
    ressource: Mapped[str] = mapped_column(Text)
    # Plan envoyé : budget, mots-clés, titres, descriptions, URL.
    plan: Mapped[dict] = mapped_column(JSONB)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ConnexionReseau(Locataire, Base):
    """Un compte Meta ou LinkedIn connecté, et la page / le compte publicitaire choisis par le client."""

    __tablename__ = "connexions_reseaux"

    espace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("espaces.id", ondelete="CASCADE"), primary_key=True)
    # meta ou linkedin
    plateforme: Mapped[str] = mapped_column(String(20), primary_key=True)
    jeton: Mapped[str] = mapped_column(Text)
    expire_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    compte: Mapped[str] = mapped_column(Text, default="")
    # Meta : page_id, page_nom, page_jeton, ig_id, ig_nom, ad_account ; LinkedIn : organisation, ad_account.
    donnees: Mapped[dict] = mapped_column(JSONB, default=dict)
    maj_le: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Publication(Locataire, Base):
    """Un post approuvé, publié (ou programmé) sur Facebook, Instagram ou LinkedIn."""

    __tablename__ = "publications"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(index=True)
    # facebook, instagram ou linkedin
    plateforme: Mapped[str] = mapped_column(String(20))
    texte: Mapped[str] = mapped_column(Text)
    image_url: Mapped[str] = mapped_column(Text, default="")
    # programmee -> publiee | echec | annulee
    statut: Mapped[str] = mapped_column(String(20), default="programmee")
    programmee_le: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    publiee_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lien: Mapped[str] = mapped_column(Text, default="")
    erreur: Mapped[str | None] = mapped_column(Text)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Media(Locataire, Base):
    """Une image envoyée par le client. Le fichier est dans le stockage ; ici, sa fiche."""

    __tablename__ = "medias"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Mission à laquelle l'image est jointe (vide tant que la demande n'est pas envoyée).
    job_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    nom: Mapped[str] = mapped_column(String(200))
    taille: Mapped[int] = mapped_column()
    largeur: Mapped[int] = mapped_column()
    hauteur: Mapped[int] = mapped_column()
    cle: Mapped[str] = mapped_column(Text)
    # Adresse impossible à deviner, valable seulement jusqu'à partage_jusquau.
    jeton: Mapped[str] = mapped_column(String(64), unique=True)
    partage_jusquau: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MessageEntrant(Locataire, Base):
    """Un commentaire ou un message privé reçu sur un réseau social, gardé jusqu'à ce que le client l'ait traité.

    Un commentaire est unique par son identifiant ; une conversation privée l'est par son auteur : un nouveau
    message du même auteur remplace le précédent et repasse la conversation « à traiter ».
    """

    __tablename__ = "messages_entrants"
    __table_args__ = (
        UniqueConstraint("espace_id", "plateforme", "type", "id_externe", name="uq_message_entrant"),
        # La boîte se lit par statut, du plus récent au plus ancien.
        Index("ix_messages_entrants_liste", "espace_id", "statut", "date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # facebook, instagram ou linkedin ; commentaire ou message
    plateforme: Mapped[str] = mapped_column(String(20))
    type: Mapped[str] = mapped_column(String(20))
    # Identifiant chez le réseau : celui du commentaire, ou celui de l'auteur pour un message privé.
    id_externe: Mapped[str] = mapped_column(Text)
    auteur: Mapped[str] = mapped_column(Text, default="")
    texte: Mapped[str] = mapped_column(Text, default="")
    contexte: Mapped[str] = mapped_column(Text, default="")
    lien: Mapped[str | None] = mapped_column(Text)
    date: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # a_traiter -> traite | ignore
    statut: Mapped[str] = mapped_column(String(12), default="a_traiter")
    recu_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Credit(Locataire, Base):
    """Le crédit prépayé d'un modèle (un par fournisseur), décompté à chaque appel en mode réel."""

    __tablename__ = "credits"

    espace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("espaces.id", ondelete="CASCADE"), primary_key=True)
    fournisseur: Mapped[str] = mapped_column(String(20), primary_key=True)
    solde_eur: Mapped[float] = mapped_column(default=0)
    # Solde juste après la dernière recharge : base du pourcentage restant.
    reference_eur: Mapped[float] = mapped_column(default=0)
    total_recharge_eur: Mapped[float] = mapped_column(default=0)
    maj_le: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Recharge(Locataire, Base):
    """Un achat de crédit par Stripe Checkout ; le crédit n'est ajouté qu'une fois le paiement confirmé."""

    __tablename__ = "recharges"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    fournisseur: Mapped[str] = mapped_column(String(20))
    montant_eur: Mapped[float] = mapped_column()
    # en_attente -> payee | abandonnee
    statut: Mapped[str] = mapped_column(String(20), default="en_attente")
    stripe_session: Mapped[str | None] = mapped_column(Text, unique=True)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    payee_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Facture Stripe de la recharge (PDF), connue après le paiement.
    facture_pdf: Mapped[str | None] = mapped_column(Text)


class CompteFacturation(Locataire, Base):
    """Le client Stripe d'un espace et ses informations de facturation (une ligne par espace)."""

    __tablename__ = "compte_facturation"

    espace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("espaces.id", ondelete="CASCADE"), primary_key=True)
    stripe_client: Mapped[str | None] = mapped_column(Text)
    raison_sociale: Mapped[str] = mapped_column(Text, default="")
    email: Mapped[str] = mapped_column(Text, default="")
    adresse: Mapped[str] = mapped_column(Text, default="")
    code_postal: Mapped[str] = mapped_column(Text, default="")
    ville: Mapped[str] = mapped_column(Text, default="")
    pays: Mapped[str] = mapped_column(String(2), default="FR")
    tva_intracom: Mapped[str] = mapped_column(Text, default="")
    # Moyen de paiement prélevé pour la facture mensuelle (identifiant Stripe), et taux de TVA Stripe.
    moyen_defaut: Mapped[str | None] = mapped_column(Text)
    taux_tva_stripe: Mapped[str | None] = mapped_column(Text)
    maj_le: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Facture(Locataire, Base):
    """La facture d'un mois : la consommation qui n'a pas été payée par un crédit prépayé."""

    __tablename__ = "factures"
    __table_args__ = (UniqueConstraint("espace_id", "periode", name="factures_espace_periode_key"),)
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # AAAA-MM
    periode: Mapped[str] = mapped_column(String(7))
    numero: Mapped[str] = mapped_column(Text, default="")
    montant_ht: Mapped[float] = mapped_column()
    tva: Mapped[float] = mapped_column()
    montant_ttc: Mapped[float] = mapped_column()
    # a_payer -> payee | echec
    statut: Mapped[str] = mapped_column(String(20), default="a_payer")
    lignes: Mapped[list] = mapped_column(JSONB, default=list)
    stripe_facture: Mapped[str | None] = mapped_column(Text, unique=True)
    lien: Mapped[str] = mapped_column(Text, default="")
    pdf: Mapped[str] = mapped_column(Text, default="")
    erreur: Mapped[str | None] = mapped_column(Text)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    payee_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AlerteBudget(Locataire, Base):
    """Un seuil de dépense mensuelle : prévient une fois par mois quand il est franchi."""

    __tablename__ = "alertes_budget"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    seuil_eur: Mapped[float] = mapped_column()
    par_email: Mapped[bool] = mapped_column(default=False)
    # Mois (AAAA-MM) et moment du dernier franchissement.
    periode_declenchee: Mapped[str | None] = mapped_column(String(7))
    declenchee_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Consommation(Locataire, Base):
    """Un appel à un modèle d'IA : tokens, recherches web et coût estimé, pour le tableau de bord."""

    __tablename__ = "consommation"
    __mapper_args__ = {"eager_defaults": True}

    # Null : consommation de la plateforme elle-même (équipe de la semaine), facturée à personne.
    espace_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("espaces.id", ondelete="CASCADE"), index=True)
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # mission, test de charge, détection du site, aperçu, Google Ads, équipe de la semaine
    source: Mapped[str] = mapped_column(String(40), index=True)
    job_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    fournisseur: Mapped[str] = mapped_column(String(20))
    modele: Mapped[str] = mapped_column(Text)
    tokens_entree: Mapped[int] = mapped_column(default=0)
    tokens_sortie: Mapped[int] = mapped_column(default=0)
    tokens_cache: Mapped[int] = mapped_column(default=0)
    recherches_web: Mapped[int] = mapped_column(default=0)
    # Estimation en dollars d'après les prix publics ; null si le prix du modèle est inconnu.
    cout_usd: Mapped[float | None] = mapped_column()
    # Montant décompté du crédit du client (prix public converti en euros + marge) ; null hors facturation.
    facture_eur: Mapped[float | None] = mapped_column()
    # « credit » (décompté d'un crédit prépayé) ou « facture » (sur la facture du mois) ; null hors facturation.
    paye_par: Mapped[str | None] = mapped_column(String(10))
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class Semaine(Base):
    """Une recherche de l'équipe de la semaine : son état, sa source et la période couverte."""

    __tablename__ = "semaines"
    __mapper_args__ = {"eager_defaults": True}

    # Dernier jour de la période de 7 jours couverte.
    jusquau: Mapped[date] = mapped_column(Date, primary_key=True)
    # en_cours -> pret | echec
    statut: Mapped[str] = mapped_column(String(20), default="en_cours")
    # D'où vient l'équipe (ex. « UEFA – Ligue des champions, journée 3 ») et la page lue.
    source: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(Text, default="")
    erreur: Mapped[str | None] = mapped_column(Text)
    maj_le: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class JoueurSemaine(Base):
    """Un joueur (ou l'entraîneur) de l'équipe de la semaine, placé au poste d'un agent ou sur le banc."""

    __tablename__ = "joueurs_semaine"

    jusquau: Mapped[date] = mapped_column(Date, primary_key=True)
    # Place : clé d'un agent, « relecture » (gardien), « auto » (entraîneur) ou « banc_<fournisseur> ».
    role: Mapped[str] = mapped_column(String(20), primary_key=True)
    nom: Mapped[str] = mapped_column(Text)
    photo: Mapped[str] = mapped_column(Text, default="")
    club: Mapped[str] = mapped_column(Text, default="")
    # G, D, M, A, ou E pour l'entraîneur.
    poste: Mapped[str] = mapped_column(String(1))
    # Pour l'entraîneur : pourquoi il a été choisi.
    detail: Mapped[str] = mapped_column(Text, default="")


# Tables qui ont reçu la colonne espace_id avec l'arrivée des comptes.
TABLES_CLIENT = (
    "jobs", "marque", "objectifs", "affectations", "connexion_google", "campagnes_ads", "connexions_reseaux",
    "publications", "credits", "recharges", "compte_facturation", "factures", "alertes_budget", "consommation",
)
# Tables dont la clé devient l'espace (une ligne par client) ou (espace, ancienne clé).
CLES_PAR_ESPACE = {
    "marque": "espace_id", "connexion_google": "espace_id", "compte_facturation": "espace_id",
    "connexions_reseaux": "espace_id, plateforme", "credits": "espace_id, fournisseur",
    "affectations": "espace_id, agent",
}


async def _migrer_espaces(conn) -> None:
    """Base antérieure aux comptes : rattache les données existantes à l'espace historique (sans rien effacer)."""
    for table in TABLES_CLIENT:
        await conn.execute(text(
            f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS espace_id UUID REFERENCES espaces(id) ON DELETE CASCADE"
        ))
        orphelines = await conn.scalar(text(f"SELECT EXISTS (SELECT 1 FROM {table} WHERE espace_id IS NULL)"))
        if orphelines and table != "consommation":
            await conn.execute(text(
                "INSERT INTO espaces (id, nom) VALUES (:id, 'Espace historique') ON CONFLICT (id) DO NOTHING"
            ), {"id": ESPACE_HISTORIQUE})
            await conn.execute(text(f"UPDATE {table} SET espace_id = :id WHERE espace_id IS NULL"),
                               {"id": ESPACE_HISTORIQUE})
        elif orphelines:
            # Consommation : l'équipe de la semaine reste à la plateforme, le reste revient au client historique.
            await conn.execute(text(
                "INSERT INTO espaces (id, nom) VALUES (:id, 'Espace historique') ON CONFLICT (id) DO NOTHING"
            ), {"id": ESPACE_HISTORIQUE})
            await conn.execute(text(
                "UPDATE consommation SET espace_id = :id WHERE espace_id IS NULL AND source <> 'équipe de la semaine'"
            ), {"id": ESPACE_HISTORIQUE})
        if table != "consommation":
            await conn.execute(text(f"ALTER TABLE {table} ALTER COLUMN espace_id SET NOT NULL"))
        await conn.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{table}_espace_id ON {table} (espace_id)"))

    for table, cle in CLES_PAR_ESPACE.items():
        deja = await conn.scalar(text(
            "SELECT EXISTS (SELECT 1 FROM information_schema.key_column_usage "
            "WHERE table_name = :t AND constraint_name = :c AND column_name = 'espace_id')"
        ), {"t": table, "c": f"{table}_pkey"})
        if deja:
            continue
        await conn.execute(text(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {table}_pkey"))
        if cle == "espace_id":
            # L'ancienne clé était id = 1 : elle n'a plus de sens.
            await conn.execute(text(f"ALTER TABLE {table} DROP COLUMN IF EXISTS id"))
        await conn.execute(text(f"ALTER TABLE {table} ADD PRIMARY KEY ({cle})"))

    # Une facture par mois et par client (et non plus une par mois).
    await conn.execute(text("ALTER TABLE factures DROP CONSTRAINT IF EXISTS factures_periode_key"))
    await conn.execute(text(
        "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'factures_espace_periode_key') "
        "THEN ALTER TABLE factures ADD CONSTRAINT factures_espace_periode_key UNIQUE (espace_id, periode); END IF; END $$"
    ))


def objectifs_de_depart(espace: uuid.UUID) -> list[Objectif]:
    """Un nouvel espace démarre avec les objectifs de la fiche de chaque agent."""
    return [Objectif(espace_id=espace, agent=a.cle, titre=titre) for a in AGENTS.values() for titre in a.objectifs]


def creer_moteur() -> AsyncEngine:
    r = settings()
    return create_async_engine(
        r.database_url, pool_pre_ping=True, pool_size=r.db_pool, max_overflow=r.db_pool_debordement,
        pool_recycle=1800,
    )


def creer_sessions(moteur: AsyncEngine) -> async_sessionmaker:
    return async_sessionmaker(moteur, expire_on_commit=False)


async def initialiser(moteur: AsyncEngine, essais: int = 15) -> None:
    """Crée les tables. Attend la base si elle n'est pas encore prête (démarrage d'un cluster)."""
    for essai in range(1, essais + 1):
        try:
            async with moteur.begin() as conn:
                # Plusieurs pods démarrent en même temps : un verrou évite qu'ils créent la table ensemble.
                await conn.execute(text("SELECT pg_advisory_xact_lock(4242)"))
                # Base créée par la première version (colonnes sujet/format) : on la met de côté sans rien effacer.
                await conn.execute(text(
                    "DO $$ BEGIN "
                    "IF EXISTS (SELECT 1 FROM information_schema.columns "
                    "WHERE table_name = 'jobs' AND column_name = 'sujet') "
                    "THEN ALTER TABLE jobs RENAME TO jobs_v1; "
                    "ALTER INDEX IF EXISTS jobs_pkey RENAME TO jobs_v1_pkey; "
                    "ALTER INDEX IF EXISTS ix_jobs_statut RENAME TO ix_jobs_v1_statut; END IF; END $$"
                ))
                await conn.run_sync(Base.metadata.create_all)
                # Colonnes ajoutées au profil de marque après sa création : create_all ne modifie pas une table existante.
                for colonne in (
                    "theme_id TEXT NOT NULL DEFAULT 'neutral'",
                    "detected_sector TEXT NOT NULL DEFAULT ''",
                    "theme_confirmed BOOLEAN NOT NULL DEFAULT false",
                    "missions_suggerees JSONB NOT NULL DEFAULT '[]'::jsonb",
                    "logo_cle TEXT",
                    "couleur VARCHAR(7)",
                    "identite_site TEXT",
                    "publication_auto JSONB NOT NULL DEFAULT '{}'::jsonb",
                    "budget_pub_mensuel_eur DOUBLE PRECISION NOT NULL DEFAULT 0",
                    "budget_ia_mensuel_eur DOUBLE PRECISION NOT NULL DEFAULT 0",
                ):
                    await conn.execute(text(f"ALTER TABLE marque ADD COLUMN IF NOT EXISTS {colonne}"))
                await conn.execute(text("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS apercu JSONB"))
                await conn.execute(text("ALTER TABLE propositions ADD COLUMN IF NOT EXISTS media_id UUID"))
                await conn.execute(text("ALTER TABLE espaces ADD COLUMN IF NOT EXISTS formule TEXT NOT NULL DEFAULT 'essentiel'"))
                await conn.execute(text("ALTER TABLE consommation ADD COLUMN IF NOT EXISTS facture_eur DOUBLE PRECISION"))
                await conn.execute(text("ALTER TABLE consommation ADD COLUMN IF NOT EXISTS paye_par VARCHAR(10)"))
                await conn.execute(text("ALTER TABLE recharges ADD COLUMN IF NOT EXISTS facture_pdf TEXT"))
                await conn.execute(text(
                    "ALTER TABLE marque ADD COLUMN IF NOT EXISTS presentation JSONB NOT NULL DEFAULT '{}'::jsonb"
                ))
                await conn.execute(text(
                    "ALTER TABLE campagnes_ads ADD COLUMN IF NOT EXISTS plateforme TEXT NOT NULL DEFAULT 'google'"
                ))
                await _migrer_espaces(conn)
            return
        except OSError as e:
            if essai == essais:
                raise
            log.warning("Base injoignable (%s), nouvel essai dans 2 s (%d/%d)", e, essai, essais)
            await asyncio.sleep(2)
