export type Format = "linkedin" | "tweet" | "email";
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
  sujet: string;
  format: Format;
  statut: Statut;
  etapes: Etape[];
  resultat: string | null;
  erreur: string | null;
  pod_api: string;
  tentatives: number;
  cree_le: string;
  maj_le: string;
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
  if (!reponse.ok) throw new Error(`${reponse.status} ${await reponse.text()}`);
  return reponse.json();
}

export const api = {
  info: () => requete<Info>("/info"),
  jobs: () => requete<Job[]>("/jobs"),
  creer: (sujet: string, format: Format) =>
    requete<Job>("/jobs", { method: "POST", body: JSON.stringify({ sujet, format }) }),
  lot: (nombre: number, format: Format) =>
    requete<Job[]>("/jobs/lot", { method: "POST", body: JSON.stringify({ nombre, format }) }),
};
