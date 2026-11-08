export type CleAgent = "contenu" | "seo" | "ads" | "veille" | "social" | "reporting";
export type ChoixAgent = "auto" | CleAgent;
export type Statut = "en_attente" | "en_cours" | "termine" | "echec";

export interface Etape {
  nom: string;
  pod: string;
  debut: string;
  fin: string;
  sortie: string;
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
  generateur: "simule" | "claude" | "gemini";
  modele: string;
}

async function requete<T>(chemin: string, init?: RequestInit): Promise<T> {
  const reponse = await fetch(`/api${chemin}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!reponse.ok) throw new Error(`${reponse.status} ${await reponse.text()}`);
  return reponse.status === 204 ? (undefined as T) : reponse.json();
}

export const api = {
  info: () => requete<Info>("/info"),
  agents: () => requete<Agent[]>("/agents"),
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
