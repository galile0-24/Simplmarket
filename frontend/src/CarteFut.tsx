import type { Objectif, StatsAgent } from "./api";
import { IconeAgent, useJoueurs, type Role } from "./ui";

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

const NIVEAUX = {
  or: { fond: "linear-gradient(160deg, #fbeeb0 0%, #e6c35c 45%, #b8902f 100%)", encre: "#3b2a05" },
  argent: { fond: "linear-gradient(160deg, #f8fafc 0%, #cbd5e1 50%, #8b98aa 100%)", encre: "#1e293b" },
  bronze: { fond: "linear-gradient(160deg, #f6d2ae 0%, #c98a55 50%, #8a5530 100%)", encre: "#3b1f0a" },
};

export const niveau = (note: number) => (note >= 75 ? "or" : note >= 65 ? "argent" : "bronze");

/** Carte façon FIFA Ultimate Team : note, poste, maillot, nom et six attributs. */
export function CarteFut({
  role,
  notes,
  actif,
  fournisseur,
  onClick,
  className = "",
}: {
  role: Role;
  notes: Notes;
  actif?: boolean;
  // Le modèle d'IA qui joue ce joueur (Claude, DeepSeek, Gemini, GPT), écrit sous son nom.
  fournisseur: string;
  onClick?: () => void;
  className?: string;
}) {
  const j = useJoueurs()[role];
  const n = NIVEAUX[niveau(notes.note)];
  return (
    <button
      onClick={onClick}
      title={`${j.nom} · ${j.poste} · ${fournisseur}`}
      className={`@container block aspect-[5/7] transition-transform hover:-translate-y-1 hover:scale-[1.03] ${
        actif ? "scale-[1.06] drop-shadow-[0_0_14px_rgba(255,255,255,0.55)]" : "drop-shadow-[0_6px_10px_rgba(0,0,0,0.35)]"
      } ${className}`}
    >
      <div
        className="relative flex h-full w-full flex-col items-center"
        style={{
          background: n.fond,
          color: n.encre,
          clipPath: "polygon(10% 0, 90% 0, 100% 6%, 100% 86%, 50% 100%, 0 86%, 0 6%)",
        }}
      >
        <div className="absolute top-[7%] left-[10%] flex flex-col items-center leading-none">
          <span className="text-[19cqw] font-bold tracking-tighter">{notes.note}</span>
          <span className="mt-[2cqw] text-[8cqw] font-semibold">{j.position}</span>
        </div>
        <IconeAgent agent={role} className="mt-[11%] ml-[18%] h-[46cqw] w-[46cqw]" />
        <p className="mt-[3%] w-[80%] truncate text-center text-[10.5cqw] leading-tight font-bold tracking-tight uppercase">
          {j.nom}
        </p>
        <p className="w-[80%] truncate border-b border-current/25 pb-[2%] text-center text-[6.5cqw] font-semibold opacity-75">
          {fournisseur}
        </p>
        <div className="mt-[3%] grid grid-cols-2 gap-x-[8cqw] text-[7.5cqw] leading-[1.35] tabular-nums">
          {notes.attributs.map((a) => (
            <span key={a.cle}>
              <b>{a.valeur}</b> {a.cle}
            </span>
          ))}
        </div>
      </div>
    </button>
  );
}
