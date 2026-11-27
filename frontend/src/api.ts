export type CleAgent = "contenu" | "seo" | "ads" | "veille" | "social" | "reporting";
export type ChoixAgent = "auto" | CleAgent;
export type Statut = "en_attente" | "en_cours" | "termine" | "echec";

export type Fournisseur = "claude" | "deepseek" | "gemini" | "openai";

export interface Etape {
  nom: string;
  pod: string;
  debut: string;
  fin: string;
  sortie: string;
  modele?: Fournisseur | null;
}

export interface Remplacant {
  cle: Fournisseur;
  nom: string;
  modele: string;
  disponible: boolean;
  stats: StatsAgent;
}

export interface JoueurSemaine {
  // Clé d'un agent, « relecture » (gardien), « auto » (entraîneur) ou « banc_<fournisseur> ».
  role: string;
  nom: string;
  photo: string;
  club: string;
  // G, D, M, A, ou E pour l'entraîneur.
  poste: string;
  detail: string;
}

export interface BenchmarkModele {
  // Modèle Artificial Analysis retenu pour ce fournisseur.
  nom: string;
  slug: string;
  note: number;
  attributs: { cle: string; libelle: string; valeur: number; detail: string }[];
}

export interface Benchmarks {
  configure: boolean;
  fournisseurs: Partial<Record<Fournisseur, BenchmarkModele | null>>;
  maj_le: string | null;
}

export interface EtatGoogle {
  configure: boolean;
  ads_configure: boolean;
  connecte: boolean;
  email: string;
  site_search_console: string;
  sites: string[];
  erreur: string | null;
}

export interface PageSpeed {
  url: string;
  performance: number | null;
  seo: number | null;
  lcp_ms: number | null;
  inp_ms: number | null;
  cls: number | null;
  lcp_labo: string | null;
  pistes: { titre: string; gain_ms: number }[];
}

export interface CampagneAds {
  id: string;
  job_id: string;
  nom: string;
  ressource: string;
  plan: {
    budget_quotidien_eur: number;
    url_finale: string;
    mots_cles: string[];
    titres: string[];
    descriptions: string[];
    // Campagnes e-mail Brevo.
    objet?: string;
    liste?: string | null;
    expediteur?: string | null;
    programmee?: string | null;
  };
  cree_le: string;
  statut: string | null;
  budget_quotidien: number | null;
  impressions: number | null;
  clics: number | null;
  cout: number | null;
  conversions: number | null;
}

export type Plateforme = "linkedin" | "instagram" | "facebook" | "x" | "tiktok";

/** Un contenu prêt à poster, tiré d'un livrable, pour le prévisualiser. */
export interface FichePage {
  a_propos: string | null;
  description: string | null;
  telephone: string | null;
  site: string | null;
  email: string | null;
}

export interface Publication {
  type: "social" | "annonce" | "email" | "article" | "page_facebook";
  plateforme: Plateforme | null;
  titre: string | null;
  texte: string;
  hashtags: string[];
  visuel: string | null;
  titres: string[];
  descriptions: string[];
  fiche: FichePage | null;
  appliquee_le: string | null;
}

export type ModificationPublication = Pick<Publication, "titre" | "texte" | "hashtags" | "titres" | "descriptions"> & {
  fiche?: FichePage | null;
};

export interface Proposition {
  id: string;
  expert: CleAgent;
  titre: string;
  description: string;
  priorite: number;
  type: "publication" | "campagne_sponsorisee" | "article" | "reglage";
  contenu: Publication;
  budget_propose: number | null;
  duree_proposee: number | null;
  statut: "proposee" | "modifiee" | "approuvee" | "refusee" | "appliquee";
  semaine: string;
  budget_reserve: number;
  media_id?: string | null;
  job_id: string | null;
  resultat: string | null;
  regie: "meta" | "google" | "linkedin" | null;
  portee: [number, number] | null;
  conversation_id: string | null;
  liens?: { libelle: string; url: string }[];
}

export interface EtatBrevo {
  connecte: boolean;
  compte: string;
  expediteur: string | null;
  liste: string | null;
  options: {
    expediteurs?: { id: string; nom: string; email: string }[];
    listes?: { id: string; nom: string; abonnes: number }[];
  };
  erreur: string | null;
}

export interface BudgetPub {
  enveloppe: number;
  reserve: number;
  disponible: number;
}

export interface ModificationProposition {
  contenu?: ModificationPublication;
  media_id?: string | null;
  budget_propose?: number | null;
  duree_proposee?: number | null;
}

/** Ce que la Page Facebook affiche aujourd'hui. Horaires : clés mon_1_open, mon_1_close… */
export interface PageFacebook {
  nom: string;
  lien: string;
  a_propos: string;
  description: string;
  telephone: string;
  site: string;
  email: string;
  adresse: string;
  horaires: Record<string, string>;
  couverture: string;
}

export type ModificationPage = Partial<Omit<PageFacebook, "nom" | "lien" | "adresse" | "couverture">> & {
  couverture_media_id?: string | null;
};

export interface PublicationAuto {
  actif: boolean;
  reseaux: Reseau[];
}

export interface PosteConsommation {
  cle: string;
  fournisseur: string | null;
  appels: number;
  tokens_entree: number;
  tokens_sortie: number;
  recherches_web: number;
  cout_usd: number;
}

export interface TableauDeBord {
  mode: "demo" | "reel";
  jours: number;
  missions: {
    total: number;
    terminees: number;
    echecs: number;
    en_cours: number;
    approuvees: number;
    duree_moyenne: number | null;
  };
  par_jour: { date: string; missions: number; terminees: number; tokens: number; cout_usd: number }[];
  par_expert: { agent: CleAgent | string; missions: number; terminees: number; approuvees: number; duree_moyenne: number | null }[];
  consommation: {
    appels: number;
    tokens_entree: number;
    tokens_sortie: number;
    tokens_cache: number;
    recherches_web: number;
    cout_usd: number;
    appels_sans_prix: number;
    cout_par_mission: number | null;
    cout_mois: number;
    budget_mensuel: number | null;
  };
  par_source: PosteConsommation[];
  par_modele: PosteConsommation[];
}

export type Reseau = "facebook" | "instagram" | "linkedin" | "tiktok";

export interface CompteReseau {
  plateforme: "meta" | "linkedin" | "tiktok";
  nom: string;
  configure: boolean;
  connecte: boolean;
  compte: string;
  expire_le: string | null;
  choix: Record<string, string | null>;
  options: {
    pages?: { id: string; nom: string; instagram: { id: string; username: string } | null }[];
    organisations?: { id: string; nom: string }[];
    comptes_pub?: { id: string; nom: string; devise?: string }[];
  };
  erreur: string | null;
}

export interface PublicationReseau {
  id: string;
  job_id: string;
  plateforme: Reseau;
  texte: string;
  image_url: string;
  // envoyee : brouillon déposé dans l'appli TikTok du client.
  statut: "programmee" | "publiee" | "envoyee" | "echec" | "annulee";
  programmee_le: string;
  publiee_le: string | null;
  lien: string;
  erreur: string | null;
}

export interface LigneRapport {
  mois: string;
  verse: number;
  ia: number;
  pub: number;
  autre: number;
  total: number;
  missions: number;
  publications: number;
  campagnes: number;
  emails: number;
  propositions_approuvees: number;
  cout_ia_par_mission: number | null;
  cout_par_publication: number | null;
}

export interface Portefeuille {
  verse: number;
  depense: number;
  solde: number;
  ia: number;
  pub: number;
  autre: number;
  actif: boolean;
  pub_incomplete: boolean;
  mois: LigneRapport[];
  mouvements: { id: string; type: "versement" | "depense"; categorie: "ia" | "pub" | "autre" | null; montant: number; libelle: string; jour: string }[];
}

export interface MouvementEntree {
  type: "versement" | "depense";
  categorie?: "ia" | "pub" | "autre" | null;
  montant: number;
  libelle: string;
  jour?: string | null;
}

export interface Budget {
  total: number;
  ia: { budget: number; utilise: number; pourcentage: number };
  pub: { budget: number; utilise: number; pourcentage: number };
  ia_par_defaut: boolean;
  mode: "normal" | "allege" | "pause";
  portefeuille_vide?: boolean;
  renouvellement: string;
}

export type StatutHistorique = "programmee" | "publiee" | "echec" | "annulee";

export interface PageHistorique {
  elements: PublicationReseau[];
  compteurs: Record<StatutHistorique, number>;
  suite: boolean;
}

export interface MediaClient {
  id: string;
  job_id: string | null;
  nom: string;
  largeur: number;
  hauteur: number;
}

export const urlMedia = (id: string) => `/api/medias/${id}/fichier`;

export type StatutBoite = "a_traiter" | "traite" | "ignore";

export interface ElementBoite {
  // Ligne de la boîte (null pour les exemples de la démo).
  cle: string | null;
  statut: StatutBoite;
  plateforme: Reseau;
  type: "commentaire" | "message";
  id: string;
  auteur: string;
  texte: string;
  date: string | null;
  contexte: string;
  lien: string | null;
  exemple: boolean;
}

export interface PageBoite {
  elements: ElementBoite[];
  erreurs: string[];
  exemples: boolean;
  compteurs: Record<StatutBoite, number>;
  suite: boolean;
  quota_atteint: boolean;
}

export interface StatReseau {
  plateforme: Reseau;
  compte: string;
  abonnes: number;
  posts_recents: number | null;
  interactions: number;
}

/** Une action datée, pour la frise du tableau de bord. */
export interface Evenement {
  date: string;
  type:
    | "mission_confiee"
    | "livrable_pret"
    | "livrable_approuve"
    | "mission_echec"
    | "publication_programmee"
    | "publication_publiee"
    | "publication_envoyee"
    | "publication_echec"
    | "campagne_creee"
    | "compte_connecte";
  agent: string | null;
  plateforme: string | null;
  texte: string;
  echeance: string | null;
  erreur: string | null;
  conversation_id: string | null;
  lien: string | null;
}

export interface Semaine {
  configuree: boolean;
  jusquau: string | null;
  source: string;
  url: string;
  joueurs: JoueurSemaine[];
  statut: "en_cours" | "pret" | "echec" | null;
  erreur: string | null;
}

export interface Job {
  id: string;
  conversation_id: string;
  demande: string;
  agent: ChoixAgent;
  origine: "chat" | "charge";
  statut: Statut;
  etapes: Etape[];
  resultat: string | null;
  erreur: string | null;
  approuve: boolean;
  pod_api: string;
  tentatives: number;
  cree_le: string;
  maj_le: string;
}

export interface Conversation {
  id: string;
  titre: string;
  agent: ChoixAgent;
  statut: Statut;
  maj_le: string;
}

export interface Agent {
  cle: CleAgent;
  nom: string;
  description: string;
  exemples: string[];
  outils: string[];
  missions: string[];
}

export interface StatsAgent {
  taches: number;
  terminees: number;
  echecs: number;
  approuvees: number;
  duree_moyenne: number | null;
  recentes: number;
  derniere: string | null;
}

export type StatutObjectif = "a_faire" | "en_cours" | "fait";

export interface Objectif {
  id: string;
  agent: CleAgent;
  titre: string;
  statut: StatutObjectif;
  cree_le: string;
}

export interface Marque {
  nom: string;
  site: string;
  secteur: string;
  description: string;
  cible: string;
  ton: string;
  concurrents: string;
  // Présentation facultative : histoire, offres, zone, atouts, a_eviter.
  presentation: Record<string, string>;
}

/** Clés de rôle des thèmes : stables, quel que soit l'habillage. */
export type CleRole =
  | "supervisor"
  | "content"
  | "seo"
  | "ads"
  | "market_watch"
  | "social"
  | "reporting"
  | "reviewer"
  | "bench";

export interface RoleTheme {
  title: string;
  persona_name: string;
  tagline: string;
  avatar: {
    couleur: string;
    secondaire: string;
    encre: string;
    motif: "uni" | "rayures" | "damier";
    symbole: string;
    alt: string;
  };
}

export interface Theme {
  id: string;
  label: string;
  description: string;
  sectors: string[];
  vocabulary: {
    team: string;
    mission: string;
    missions: string;
    deliverable_ready: string;
    substitute: string;
    step_received: string;
    step_working: string;
    step_review: string;
    step_ready: string;
  };
  roles: Record<CleRole, RoleTheme>;
  tiers: { bronze: string; silver: string; gold: string };
}

export interface Catalogue {
  themes: Theme[];
  defaut: string;
  sensitive_sectors: string[];
  cles_internes: Record<CleRole, string>;
}

export interface MissionSuggeree {
  label: string;
  role_key: CleRole;
  brief: string;
}

/** Le profil complet : les champs du formulaire, plus le thème et les missions issus de la détection. */
export interface Profil extends Marque {
  theme_id: string;
  detected_sector: string;
  theme_confirmed: boolean;
  missions_suggerees: MissionSuggeree[];
  couleur: string | null;
  logo_version: string | null;
  identite_en_cours: boolean;
}

export interface Detection {
  ok: boolean;
  theme_id: string;
  suggested_theme_id: string | null;
  sector: string;
  confidence: number;
  sensitive: boolean;
  reason: string;
  message: string;
  champs_remplis: string[];
  confirmation_requise: boolean;
  site_actuel: string;
  suggested_missions: MissionSuggeree[];
  mode: "demo" | "reel";
}

export interface Info {
  pod: string;
  generateur: "simule" | "gemini";
  modele: string;
  // Fournisseurs de connexion configurés : « google », « microsoft », « apple ».
  connexions_externes?: string[];
}

export interface RechargeCredit {
  id: string;
  fournisseur: Fournisseur;
  montant_eur: number;
  statut: "en_attente" | "payee" | "abandonnee";
  cree_le: string;
  payee_le: string | null;
}

export interface CreditModele {
  fournisseur: Fournisseur;
  nom: string;
  modele: string;
  disponible: boolean;
  solde_eur: number;
  reference_eur: number;
  // null : jamais rechargé.
  pourcentage: number | null;
  conso_30j_eur: number;
  jours_restants: number | null;
  alerte: boolean;
}

export interface Credits {
  facturation_active: boolean;
  mode_test: boolean;
  marge: number;
  packs: number[];
  montant_min: number;
  montant_max: number;
  modeles: CreditModele[];
  recharges: RechargeCredit[];
  revenus_recharges_eur: number;
  marge_gagnee_eur: number;
}

export interface CompteFacturation {
  raison_sociale: string;
  email: string;
  adresse: string;
  code_postal: string;
  ville: string;
  pays: string;
  tva_intracom: string;
}

export interface MoisFacturation {
  periode: string;
  total_eur: number;
  credit_eur: number;
  facture_eur: number;
  projection_eur: number;
  jours_ecoules: number;
  jours_mois: number;
  par_modele: Record<string, number>;
  par_service: Record<string, number>;
  lignes_facture: { fournisseur: Fournisseur; nom: string; montant_ht: number; appels: number }[];
}

export interface AlerteBudget {
  id: string;
  seuil_eur: number;
  par_email: boolean;
  declenchee_ce_mois: boolean;
  declenchee_le: string | null;
}

export interface DocumentFacture {
  id: string;
  type: "mensuelle" | "recharge";
  numero: string;
  libelle: string;
  date: string;
  montant_ttc: number;
  statut: "a_payer" | "payee" | "echec";
  lien: string;
  pdf: string;
  erreur: string | null;
}

export interface Facturation {
  active: boolean;
  mode_test: boolean;
  tva: number;
  email_possible: boolean;
  a_un_moyen: boolean;
  compte: CompteFacturation;
  mois: MoisFacturation;
  alertes: AlerteBudget[];
  factures: DocumentFacture[];
}

export interface MoyenPaiement {
  id: string;
  type: "carte" | "sepa";
  libelle: string;
  derniers: string;
  expiration: string | null;
  expiree: boolean;
  pays: string;
  defaut: boolean;
}

export interface Moi {
  email: string;
  entreprise: string;
}

export type NiveauRgpd = "fort" | "encadre" | "risque";

export interface FournisseurAudit {
  cle: Fournisseur;
  nom: string;
  modele: string;
  editeur: string;
  rgpd: NiveauRgpd;
  hebergement: string;
  entrainement: string;
  resume: string;
  qualite: number;
  cout_mission_eur: number;
}

export interface Vitrine {
  fournisseurs: FournisseurAudit[];
  packs: number[];
  mode_demo: boolean;
}

export interface DemandeAudit {
  activite: string;
  missions_par_mois: number;
  donnees: "aucune" | "clients" | "sensibles";
  priorite: "qualite" | "cout" | "souverainete";
  precisions: string;
}

export interface Conseil {
  principal: FournisseurAudit;
  secours: FournisseurAudit | null;
  pourquoi: string[];
  vigilance: string[];
  budget_mensuel_eur: number;
  pack_eur: number | null;
  formule: string;
  donnees: DemandeAudit["donnees"];
}

// Émis quand l'API répond 401 (session expirée ou déconnexion ailleurs) : l'appli affiche l'écran de connexion.
export const EVENEMENT_DECONNECTE = "simplmarket:deconnecte";

async function requete<T>(chemin: string, init?: RequestInit): Promise<T> {
  const reponse = await fetch(`/api${chemin}`, {
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    ...init,
  });
  if (reponse.status === 401 && !chemin.startsWith("/auth/")) {
    window.dispatchEvent(new Event(EVENEMENT_DECONNECTE));
  }
  if (!reponse.ok) {
    // FastAPI renvoie {"detail": "..."} : on affiche le message seul quand il est lisible.
    const texte = await reponse.text();
    let detail: unknown;
    try {
      detail = JSON.parse(texte).detail;
    } catch {
      detail = undefined;
    }
    throw new Error(typeof detail === "string" ? detail : `${reponse.status} ${texte}`);
  }
  return reponse.status === 204 ? (undefined as T) : reponse.json();
}

export const api = {
  info: () => requete<Info>("/info"),
  moi: () => requete<Moi>("/auth/moi"),
  etape: (email: string) =>
    requete<{ suite: "connexion" | "inscription" }>("/auth/etape", { method: "POST", body: JSON.stringify({ email }) }),
  vitrine: () => requete<Vitrine>("/audit/fournisseurs"),
  audit: (demande: DemandeAudit) => requete<Conseil>("/audit", { method: "POST", body: JSON.stringify(demande) }),
  connexion: (email: string, mot_de_passe: string) =>
    requete<Moi>("/auth/connexion", { method: "POST", body: JSON.stringify({ email, mot_de_passe }) }),
  inscription: (email: string, mot_de_passe: string, entreprise: string) =>
    requete<Moi>("/auth/inscription", { method: "POST", body: JSON.stringify({ email, mot_de_passe, entreprise }) }),
  deconnexion: () => requete<void>("/auth/deconnexion", { method: "POST" }),
  agents: () => requete<Agent[]>("/agents"),
  banc: () => requete<Remplacant[]>("/banc"),
  // Clé : un agent, « auto » (entraîneur) ou « relecture » (gardien).
  affectations: () => requete<Record<string, Fournisseur>>("/affectations"),
  changerAffectation: (joueur: string, modele: Fournisseur) =>
    requete<Record<string, Fournisseur>>(`/affectations/${joueur}`, {
      method: "PUT",
      body: JSON.stringify({ modele }),
    }),
  semaine: () => requete<Semaine>("/semaine"),
  benchmarks: () => requete<Benchmarks>("/benchmarks"),
  tableauDeBord: (jours: number) => requete<TableauDeBord>(`/dashboard?jours=${jours}`),
  google: () => requete<EtatGoogle>("/google"),
  choisirSiteGoogle: (site: string) =>
    requete<EtatGoogle>("/google/site", { method: "PUT", body: JSON.stringify({ site }) }),
  deconnecterGoogle: () => requete<void>("/google", { method: "DELETE" }),
  pagespeed: (url: string) => requete<PageSpeed>("/google/pagespeed", { method: "POST", body: JSON.stringify({ url }) }),
  campagnesAds: () => requete<CampagneAds[]>("/google-ads/campagnes"),
  campagnes: () =>
    requete<(CampagneAds & { plateforme: "google" | "meta" | "linkedin" | "brevo"; lien: string; ouvertures?: number | null })[]>(
      "/campagnes",
    ),
  reseaux: () => requete<CompteReseau[]>("/reseaux"),
  historique: (jours: number) => requete<Evenement[]>(`/historique?jours=${jours}`),
  choisirCompteReseau: (plateforme: string, choix: { page_id?: string; organisation?: string; compte_pub?: string }) =>
    requete<CompteReseau[]>(`/reseaux/${plateforme}/compte`, { method: "PUT", body: JSON.stringify(choix) }),
  deconnecterReseau: (plateforme: string) => requete<void>(`/reseaux/${plateforme}`, { method: "DELETE" }),
  pageFacebook: () => requete<PageFacebook>("/reseaux/meta/page"),
  propositions: () => requete<Proposition[]>("/propositions?semaine=courante"),
  modifierProposition: (id: string, champs: ModificationProposition) =>
    requete<Proposition>(`/propositions/${id}`, { method: "PATCH", body: JSON.stringify(champs) }),
  approuverProposition: (id: string) => requete<Proposition>(`/propositions/${id}/approuver`, { method: "POST" }),
  refuserProposition: (id: string) => requete<Proposition>(`/propositions/${id}/refuser`, { method: "POST" }),
  budgetPub: () => requete<BudgetPub>("/budget-pub"),
  brevo: () => requete<EtatBrevo>("/brevo"),
  connecterBrevo: (cle: string) => requete<EtatBrevo>("/brevo/cle", { method: "PUT", body: JSON.stringify({ cle }) }),
  choisirBrevo: (choix: { expediteur?: string; liste?: string }) =>
    requete<EtatBrevo>("/brevo/choix", { method: "PUT", body: JSON.stringify(choix) }),
  deconnecterBrevo: () => requete<void>("/brevo", { method: "DELETE" }),
  campagneEmail: (jobId: string, quand: string | null) =>
    requete<CampagneAds>(`/jobs/${jobId}/campagne-email`, { method: "POST", body: JSON.stringify({ quand }) }),
  reglerBudgetPub: (enveloppe: number) =>
    requete<BudgetPub>("/budget-pub", { method: "PUT", body: JSON.stringify({ enveloppe }) }),
  modifierPageFacebook: (champs: ModificationPage) =>
    requete<PageFacebook>("/reseaux/meta/page", { method: "PUT", body: JSON.stringify(champs) }),
  appliquerFiche: (jobId: string, index: number) =>
    requete<{ publications: Publication[] }>(`/jobs/${jobId}/apercu/${index}/appliquer`, { method: "POST" }),
  budget: () => requete<Budget>("/budget"),
  portefeuille: () => requete<Portefeuille>("/portefeuille"),
  ajouterMouvement: (m: MouvementEntree) =>
    requete<Portefeuille>("/portefeuille/mouvements", { method: "POST", body: JSON.stringify(m) }),
  supprimerMouvement: (id: string) => requete<Portefeuille>(`/portefeuille/mouvements/${id}`, { method: "DELETE" }),
  reglerBudget: (ia: number, pub: number) =>
    requete<Budget>("/budget", { method: "PUT", body: JSON.stringify({ ia, pub }) }),
  envoyerMedia: (fichier: File) =>
    requete<MediaClient>(`/medias?nom=${encodeURIComponent(fichier.name.slice(0, 200))}`, {
      method: "POST",
      headers: { "Content-Type": fichier.type || "application/octet-stream" },
      body: fichier,
    }),
  retirerMedia: (id: string) => requete<void>(`/medias/${id}`, { method: "DELETE" }),
  mediasDuJob: (jobId: string) => requete<MediaClient[]>(`/jobs/${jobId}/medias`),
  historiquePublications: (statut: StatutHistorique | null, plateforme: Reseau | null, page: number) => {
    const params = new URLSearchParams({ page: String(page) });
    if (statut) params.set("statut", statut);
    if (plateforme) params.set("plateforme", plateforme);
    return requete<PageHistorique>(`/publications/historique?${params}`);
  },
  publier: (jobId: string, reseaux: Reseau[], quand: string | null, image_url: string | null, media_id: string | null = null) =>
    requete<PublicationReseau[]>(`/jobs/${jobId}/publier`, {
      method: "POST",
      body: JSON.stringify({ reseaux, quand, image_url, media_id }),
    }),
  publications: (jobId?: string) => requete<PublicationReseau[]>(`/publications${jobId ? `?job_id=${jobId}` : ""}`),
  annulerPublication: (id: string) => requete<PublicationReseau>(`/publications/${id}`, { method: "DELETE" }),
  creerCampagneReseau: (jobId: string, plateforme: "meta" | "linkedin") =>
    requete<CampagneAds>(`/jobs/${jobId}/campagne-reseau`, { method: "POST", body: JSON.stringify({ plateforme }) }),
  statistiquesReseaux: () => requete<{ plateformes: StatReseau[]; erreurs: string[] }>("/reseaux/statistiques"),
  boite: (statut: StatutBoite, plateforme: Reseau | null, page: number) =>
    requete<PageBoite>(
      `/boite?${new URLSearchParams({ statut, page: String(page), ...(plateforme ? { plateforme } : {}) })}`,
    ),
  actualiserBoite: () => requete<void>("/boite/actualiser", { method: "POST" }),
  statutBoite: (cles: string[], statut: StatutBoite) =>
    requete<{ modifies: number }>("/boite/statut", { method: "POST", body: JSON.stringify({ cles, statut }) }),
  repondre: (element: ElementBoite, texte: string) =>
    requete<void>("/boite/repondre", {
      method: "POST",
      body: JSON.stringify({ plateforme: element.plateforme, type: element.type, id: element.id, texte }),
    }),
  suggererReponse: (plateforme: Reseau, texte: string) =>
    requete<{ texte: string }>("/boite/suggestion", { method: "POST", body: JSON.stringify({ plateforme, texte }) }),
  creerCampagneAds: (jobId: string) => requete<CampagneAds>(`/jobs/${jobId}/google-ads`, { method: "POST" }),
  actualiserSemaine: () => requete<{ statut: string }>("/semaine/actualiser", { method: "POST" }),
  statsAgents: () => requete<Record<CleAgent, StatsAgent>>("/agents/stats"),
  objectifs: (agent: CleAgent) => requete<Objectif[]>(`/agents/${agent}/objectifs`),
  ajouterObjectif: (agent: CleAgent, titre: string) =>
    requete<Objectif>(`/agents/${agent}/objectifs`, { method: "POST", body: JSON.stringify({ titre }) }),
  modifierObjectif: (id: string, modif: { titre?: string; statut?: StatutObjectif }) =>
    requete<Objectif>(`/objectifs/${id}`, { method: "PATCH", body: JSON.stringify(modif) }),
  supprimerObjectif: (id: string) => requete<void>(`/objectifs/${id}`, { method: "DELETE" }),
  jobs: () => requete<Job[]>("/jobs"),
  conversations: () => requete<Conversation[]>("/conversations"),
  conversation: (id: string) => requete<Job[]>(`/conversations/${id}`),
  supprimerConversation: (id: string) => requete<void>(`/conversations/${id}`, { method: "DELETE" }),
  creer: (demande: string, agent: ChoixAgent, conversation_id: string | null, media_ids: string[] = []) =>
    requete<Job>("/jobs", { method: "POST", body: JSON.stringify({ demande, agent, conversation_id, media_ids }) }),
  apercu: (id: string) => requete<{ publications: Publication[] }>(`/jobs/${id}/apercu`),
  approuver: (id: string) =>
    requete<Job & { publications_auto: PublicationReseau[]; publication_auto_message: string | null }>(
      `/jobs/${id}/approuver`,
      { method: "POST" },
    ),
  modifierPublication: (jobId: string, index: number, champs: ModificationPublication) =>
    requete<{ publications: Publication[] }>(`/jobs/${jobId}/apercu/${index}`, {
      method: "PUT",
      body: JSON.stringify(champs),
    }),
  publicationAuto: () => requete<PublicationAuto>("/marque/publication-auto"),
  reglerPublicationAuto: (reglage: PublicationAuto) =>
    requete<PublicationAuto>("/marque/publication-auto", { method: "PUT", body: JSON.stringify(reglage) }),
  lot: (nombre: number) => requete<Job[]>("/jobs/lot", { method: "POST", body: JSON.stringify({ nombre }) }),
  marque: () => requete<Profil>("/marque"),
  enregistrerMarque: (marque: Marque) => requete<Profil>("/marque", { method: "PUT", body: JSON.stringify(marque) }),
  themes: () => requete<Catalogue>("/themes"),
  detecterTheme: (url: string, remplacer = false) =>
    requete<Detection>("/brand/detect-theme", { method: "POST", body: JSON.stringify({ url, remplacer }) }),
  choisirTheme: (theme_id: string) =>
    requete<Profil>("/brand/theme", { method: "PUT", body: JSON.stringify({ theme_id }) }),
  credits: () => requete<Credits>("/credits"),
  recharger: (fournisseur: Fournisseur, montant: number) =>
    requete<{ url: string }>("/credits/recharger", { method: "POST", body: JSON.stringify({ fournisseur, montant }) }),
  verifierRecharge: (sessionId: string) =>
    requete<RechargeCredit | null>(`/credits/verifier?session_id=${encodeURIComponent(sessionId)}`),
  facturation: () => requete<Facturation>("/facturation"),
  enregistrerCompte: (compte: CompteFacturation) =>
    requete<CompteFacturation>("/facturation/compte", { method: "PUT", body: JSON.stringify(compte) }),
  moyens: () => requete<MoyenPaiement[]>("/facturation/moyens"),
  ajouterMoyen: (type?: "carte" | "sepa") =>
    requete<{ url: string }>(`/facturation/moyens${type ? `?type=${type}` : ""}`, { method: "POST" }),
  confirmerMoyen: (sessionId: string) =>
    requete<{ enregistre: boolean }>(`/facturation/moyens/confirmer?session_id=${encodeURIComponent(sessionId)}`),
  moyenParDefaut: (id: string) => requete<void>(`/facturation/moyens/${id}/defaut`, { method: "PUT" }),
  retirerMoyen: (id: string) => requete<void>(`/facturation/moyens/${id}`, { method: "DELETE" }),
  ajouterAlerte: (seuil_eur: number, par_email: boolean) =>
    requete<AlerteBudget>("/facturation/alertes", { method: "POST", body: JSON.stringify({ seuil_eur, par_email }) }),
  supprimerAlerte: (id: string) => requete<void>(`/facturation/alertes/${id}`, { method: "DELETE" }),
  activite: (agent: string) => requete<Job[]>(`/agents/${agent}/activite`),
};

export const estActif = (statut: Statut) => statut === "en_attente" || statut === "en_cours";
