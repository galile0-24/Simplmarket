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
  };
  cree_le: string;
  statut: string | null;
  budget_quotidien: number | null;
  impressions: number | null;
  clics: number | null;
  cout: number | null;
  conversions: number | null;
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
}

export interface Info {
  pod: string;
  generateur: "simule" | "claude";
  modele: string;
}

async function requete<T>(chemin: string, init?: RequestInit): Promise<T> {
  const reponse = await fetch(`/api${chemin}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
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
  google: () => requete<EtatGoogle>("/google"),
  choisirSiteGoogle: (site: string) =>
    requete<EtatGoogle>("/google/site", { method: "PUT", body: JSON.stringify({ site }) }),
  deconnecterGoogle: () => requete<void>("/google", { method: "DELETE" }),
  pagespeed: (url: string) => requete<PageSpeed>("/google/pagespeed", { method: "POST", body: JSON.stringify({ url }) }),
  campagnesAds: () => requete<CampagneAds[]>("/google-ads/campagnes"),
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
  creer: (demande: string, agent: ChoixAgent, conversation_id: string | null) =>
    requete<Job>("/jobs", { method: "POST", body: JSON.stringify({ demande, agent, conversation_id }) }),
  approuver: (id: string) => requete<Job>(`/jobs/${id}/approuver`, { method: "POST" }),
  lot: (nombre: number) => requete<Job[]>("/jobs/lot", { method: "POST", body: JSON.stringify({ nombre }) }),
  marque: () => requete<Marque>("/marque"),
  enregistrerMarque: (marque: Marque) => requete<Marque>("/marque", { method: "PUT", body: JSON.stringify(marque) }),
};

export const estActif = (statut: Statut) => statut === "en_attente" || statut === "en_cours";
