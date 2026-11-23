import type { Objectif, StatsAgent } from "./api";

export interface Attribut {
  cle: string;
  libelle: string;
  valeur: number;
  detail: string;
}

export interface Notes {
  note: number;
  attributs: Attribut[];
}

// Un joueur sans historique démarre à 40 ; 99 est le maximum, comme dans FUT.
const echelle = (ratio: number) => Math.round(40 + 59 * Math.min(1, Math.max(0, ratio)));
const pourcent = (a: number, b: number) => `${Math.round((a / b) * 100)} %`;

/** Les attributs du joueur, calculés à partir de ses tâches et de sa roadmap. */
export function calculerNotes(stats?: StatsAgent, objectifs?: Objectif[]): Notes {
  const s = stats ?? { taches: 0, terminees: 0, echecs: 0, approuvees: 0, duree_moyenne: null, recentes: 0, derniere: null };
  const faits = objectifs?.filter((o) => o.statut === "fait").length ?? 0;
  const total = objectifs?.length ?? 0;
  const finies = s.terminees + s.echecs;
  const attributs: Attribut[] = [
    {
      cle: "VIT",
      libelle: "Vitesse",
      // 5 s ou moins : 99 ; 4 min ou plus : 40.
      valeur: s.duree_moyenne === null ? 40 : echelle(1 - (s.duree_moyenne - 5) / 235),
      detail: s.duree_moyenne === null ? "Aucune tâche terminée" : `${Math.round(s.duree_moyenne)} s par tâche en moyenne`,
    },
    {
      cle: "PRÉ",
      libelle: "Précision",
      valeur: finies ? echelle(s.terminees / finies) : 40,
      detail: finies ? `${pourcent(s.terminees, finies)} de tâches réussies` : "Aucune tâche finie",
    },
    {
      cle: "QUA",
      libelle: "Qualité",
      valeur: s.terminees ? echelle(s.approuvees / s.terminees) : 40,
      detail: s.terminees ? `${pourcent(s.approuvees, s.terminees)} de livrables approuvés` : "Aucun livrable",
    },
    {
      cle: "EXP",
      libelle: "Expérience",
      valeur: echelle(s.taches / 30),
      detail: `${s.taches} tâche${s.taches > 1 ? "s" : ""} au total`,
    },
    {
      cle: "OBJ",
      libelle: "Objectifs",
      valeur: total ? echelle(faits / total) : 40,
      detail: `${faits}/${total} objectifs de la roadmap atteints`,
    },
    {
      cle: "FOR",
      libelle: "Forme",
      valeur: echelle(s.recentes / 10),
      detail: `${s.recentes} tâche${s.recentes > 1 ? "s" : ""} ces 7 derniers jours`,
    },
  ];
  return { note: Math.round(attributs.reduce((n, a) => n + a.valeur, 0) / attributs.length), attributs };
}

/** Additionne les stats de plusieurs joueurs (le gardien relit le travail de toute l'équipe). */
export function cumuler(liste: StatsAgent[]): StatsAgent {
  const terminees = liste.reduce((n, s) => n + s.terminees, 0);
  const duree = liste.reduce((n, s) => n + (s.duree_moyenne ?? 0) * s.terminees, 0);
  return {
    taches: liste.reduce((n, s) => n + s.taches, 0),
    terminees,
    echecs: liste.reduce((n, s) => n + s.echecs, 0),
    approuvees: liste.reduce((n, s) => n + s.approuvees, 0),
    duree_moyenne: terminees ? duree / terminees : null,
    recentes: liste.reduce((n, s) => n + s.recentes, 0),
    derniere: liste.map((s) => s.derniere).filter(Boolean).sort().at(-1) ?? null,
  };
}

export const niveau = (note: number) => (note >= 75 ? "or" : note >= 65 ? "argent" : "bronze");
