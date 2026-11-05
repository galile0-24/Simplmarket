import { createContext, useContext, useId, useMemo, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type ChoixAgent, type Statut } from "./api";

/** Les remplaçants du banc : un joueur par modèle qui peut remplacer Claude. */
export type RoleBanc = "banc_deepseek" | "banc_gemini" | "banc_openai";

/** Le superviseur, les six agents, la relecture et le banc : chaque place est incarnée par un joueur. */
export type Role = ChoixAgent | "relecture" | RoleBanc;

export interface Joueur {
  nom: string;
  poste: string;
  // Poste sur le terrain, abrégé comme sur une carte FUT.
  position: string;
  devise: string;
  numero: string;
  // Maillot : couleur principale, couleur du motif, couleur du numéro.
  couleur: string;
  secondaire: string;
  encre: string;
  motif: "uni" | "rayures" | "damier";
}

export const JOUEURS: Record<Role, Joueur> = {
  auto: {
    nom: "Ancelotti",
    position: "ENT",
    poste: "Superviseur",
    devise: "Le coach : il lit la demande et choisit qui entre sur le terrain.",
    numero: "",
    couleur: "#475569",
    secondaire: "#475569",
    encre: "#ffffff",
    motif: "uni",
  },
  contenu: {
    nom: "Zidane",
    position: "MOC",
    poste: "Contenu",
    devise: "Le maestro : articles, newsletters et posts, avec la touche juste.",
    numero: "5",
    couleur: "#1e3a8a",
    secondaire: "#1e3a8a",
    encre: "#ffffff",
    motif: "uni",
  },
  seo: {
    nom: "Messi",
    position: "AD",
    poste: "SEO",
    devise: "La Pulga du référencement : il trouve l'espace que personne ne voit.",
    numero: "10",
    couleur: "#ffffff",
    secondaire: "#75aadb",
    encre: "#1e293b",
    motif: "rayures",
  },
  ads: {
    nom: "Cristiano",
    position: "AG",
    poste: "Publicité",
    devise: "Des campagnes qui convertissent, du ciblage à la dernière annonce.",
    numero: "7",
    couleur: "#c8102e",
    secondaire: "#c8102e",
    encre: "#ffffff",
    motif: "uni",
  },
  veille: {
    nom: "Modrić",
    position: "MC",
    poste: "Veille marché",
    devise: "Il lit le jeu avant tout le monde : concurrents, tendances, sources.",
    numero: "19",
    couleur: "#ffffff",
    secondaire: "#e3001b",
    encre: "#0b1f4b",
    motif: "damier",
  },
  social: {
    nom: "Mbappé",
    position: "BU",
    poste: "Réseaux sociaux",
    devise: "La vitesse : un calendrier éditorial et des posts pour chaque plateforme.",
    numero: "9",
    couleur: "#f5f5f5",
    secondaire: "#f5f5f5",
    encre: "#b8860b",
    motif: "uni",
  },
  reporting: {
    nom: "Kroos",
    position: "MC",
    poste: "Reporting",
    devise: "La passe parfaite : des chiffres clairs et des recommandations précises.",
    numero: "8",
    couleur: "#18181b",
    secondaire: "#18181b",
    encre: "#ffffff",
    motif: "uni",
  },
  banc_deepseek: {
    nom: "Ronaldinho",
    position: "MOC",
    poste: "Remplaçant",
    devise: "Le génie du banc : il entre quand on a besoin d'une autre inspiration.",
    numero: "10",
    couleur: "#a50044",
    secondaire: "#004d98",
    encre: "#fcd116",
    motif: "rayures",
  },
  banc_gemini: {
    nom: "Henry",
    position: "BU",
    poste: "Remplaçant",
    devise: "Le finisseur : il prend le relais et conclut l'action.",
    numero: "14",
    couleur: "#ef0107",
    secondaire: "#ef0107",
    encre: "#ffffff",
    motif: "uni",
  },
  banc_openai: {
    nom: "Neymar",
    position: "AG",
    poste: "Remplaçant",
    devise: "Le dribbleur : imprévisible, prêt à entrer à n'importe quel poste.",
    numero: "10",
    couleur: "#ffdf00",
    secondaire: "#ffdf00",
    encre: "#009c3b",
    motif: "uni",
  },
  relecture: {
    nom: "Casillas",
    position: "G",
    poste: "Relecture",
    devise: "Le dernier rempart : il vérifie et améliore chaque livrable.",
    numero: "1",
    couleur: "#16a34a",
    secondaire: "#16a34a",
    encre: "#ffffff",
    motif: "uni",
  },
};

/** Un joueur tel qu'affiché : l'équipe fixe, ou le joueur réel de l'équipe de la semaine à cette place. */
export interface JoueurAffiche extends Joueur {
  photo?: string;
  club?: string;
}

// Poste réel (G, D, M, A, E) -> abréviation de carte, pour le banc et l'entraîneur.
const POSITIONS: Record<string, string> = { G: "G", D: "DC", M: "MC", A: "BU", E: "ENT" };

const ContexteJoueurs = createContext<Record<Role, JoueurAffiche>>(JOUEURS);

/** Fournit à toute l'interface les joueurs de la semaine (mis à jour chaque lundi par le worker). */
export function FournisseurJoueurs({ children }: { children: ReactNode }) {
  const semaine = useQuery({
    queryKey: ["semaine"],
    queryFn: api.semaine,
    refetchInterval: (r) => (r.state.data?.statut === "en_cours" ? 5000 : 10 * 60_000),
  });
  const joueurs = useMemo(() => {
    const fusion: Record<Role, JoueurAffiche> = { ...JOUEURS };
    for (const r of semaine.data?.joueurs ?? []) {
      const role = r.role as Role;
      if (!(role in JOUEURS)) continue;
      // Sur le terrain, la place fixe le poste ; sur le banc et pour l'entraîneur, c'est son vrai poste.
      const surLeTerrain = !role.startsWith("banc_") && role !== "auto";
      fusion[role] = {
        ...JOUEURS[role],
        nom: r.nom,
        numero: "",
        position: surLeTerrain ? JOUEURS[role].position : (POSITIONS[r.poste] ?? JOUEURS[role].position),
        devise: r.detail || `${r.club} · ${semaine.data?.source}`,
        photo: r.photo,
        club: r.club,
      };
    }
    return fusion;
  }, [semaine.data]);
  return <ContexteJoueurs.Provider value={joueurs}>{children}</ContexteJoueurs.Provider>;
}

export const useJoueurs = () => useContext(ContexteJoueurs);

/** Noms longs (« Messi · SEO ») et courts (« Messi ») de chaque poste. */
export function useNoms() {
  const joueurs = useJoueurs();
  return useMemo(() => {
    const entrees = Object.entries(joueurs) as [Role, JoueurAffiche][];
    return {
      noms: Object.fromEntries(entrees.map(([cle, j]) => [cle, `${j.nom} · ${j.poste}`])) as Record<Role, string>,
      courts: Object.fromEntries(entrees.map(([cle, j]) => [cle, j.nom])) as Record<Role, string>,
    };
  }, [joueurs]);
}

const TAILLES = { petite: "h-5 w-5", normale: "h-7 w-7", grande: "h-16 w-16" };

/** Avatar dessiné : le maillot du joueur (couleurs, motif) et son numéro, ou ses initiales pour le coach. */
export function IconeAgent({
  agent,
  petite,
  taille = petite ? "petite" : "normale",
  className,
}: {
  agent: Role;
  petite?: boolean;
  taille?: keyof typeof TAILLES;
  // Remplace la taille prédéfinie (carte FUT).
  className?: string;
}) {
  const id = useId();
  const j = useJoueurs()[agent] ?? JOUEURS.auto;
  const marque = j.numero || j.nom.slice(0, 2).toUpperCase();
  if (j.photo) {
    return (
      <img
        src={j.photo}
        alt={j.nom}
        className={`shrink-0 rounded-full bg-white object-cover ring-1 ring-black/10 ${className ?? TAILLES[taille]}`}
      />
    );
  }
  return (
    <svg viewBox="0 0 40 40" aria-label={j.nom} role="img" className={`shrink-0 ${className ?? TAILLES[taille]}`}>
      <clipPath id={id}>
        <circle cx="20" cy="20" r="20" />
      </clipPath>
      <g clipPath={`url(#${id})`}>
        <rect width="40" height="40" fill={j.couleur} />
        {j.motif === "rayures" &&
          [3, 13, 23, 33].map((x) => <rect key={x} x={x} width="5" height="40" fill={j.secondaire} />)}
        {j.motif === "damier" &&
          [0, 1, 2, 3, 4].flatMap((l) =>
            [0, 1, 2, 3, 4]
              .filter((c) => (l + c) % 2 === 0)
              .map((c) => <rect key={`${l}-${c}`} x={c * 8} y={l * 8} width="8" height="8" fill={j.secondaire} />),
          )}
      </g>
      <circle cx="20" cy="20" r="19.5" fill="none" stroke="currentColor" strokeOpacity="0.15" />
      <text
        x="20"
        y="21"
        textAnchor="middle"
        dominantBaseline="central"
        fontSize={marque.length > 1 ? 15 : 18}
        fontWeight="700"
        fill={j.encre}
        stroke={j.motif === "uni" ? "none" : j.couleur}
        strokeWidth="3"
        paintOrder="stroke"
      >
        {marque}
      </text>
    </svg>
  );
}

export function Logo() {
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden className="text-texte">
      <rect x="2" y="2" width="9" height="9" rx="2" fill="currentColor" />
      <rect x="13" y="2" width="9" height="9" rx="4.5" fill="currentColor" opacity="0.55" />
      <rect x="2" y="13" width="9" height="9" rx="4.5" fill="currentColor" opacity="0.55" />
      <rect x="13" y="13" width="9" height="9" rx="2" fill="currentColor" />
    </svg>
  );
}

export const STATUTS: Record<Statut, { libelle: string; point: string }> = {
  en_attente: { libelle: "En file", point: "bg-bordure-forte" },
  en_cours: { libelle: "En cours", point: "bg-attente animate-pulse" },
  termine: { libelle: "Prêt", point: "bg-succes" },
  echec: { libelle: "Erreur", point: "bg-erreur" },
};

export function PastilleStatut({ statut }: { statut: Statut }) {
  const s = STATUTS[statut];
  return (
    <span className="inline-flex items-center gap-1.5 text-sm">
      <span className={`h-2.5 w-2.5 rounded-full ${s.point}`} />
      {s.libelle}
    </span>
  );
}

// Une couleur stable par pod, pour voir d'un coup d'œil quel worker a traité quoi.
const COULEURS_POD = ["bg-sky-500", "bg-violet-500", "bg-pink-500", "bg-teal-500", "bg-orange-500", "bg-lime-500"];
export function couleurPod(pod: string) {
  let h = 0;
  for (const c of pod) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return COULEURS_POD[h % COULEURS_POD.length];
}

export function duree(debut: string, fin: string) {
  const s = (new Date(fin).getTime() - new Date(debut).getTime()) / 1000;
  return s < 60 ? `${s.toFixed(1)}s` : `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`;
}

export function ilYA(date: string) {
  const s = Math.max(0, (Date.now() - new Date(date).getTime()) / 1000);
  if (s < 60) return `il y a ${Math.floor(s)} s`;
  if (s < 3600) return `il y a ${Math.floor(s / 60)} min`;
  if (s < 86400) return `il y a ${Math.floor(s / 3600)} h`;
  return `il y a ${Math.floor(s / 86400)} j`;
}

export const bouton =
  "inline-flex h-9 items-center justify-center gap-2 rounded-md px-3.5 text-sm font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-40";
export const boutonPrincipal = `${bouton} bg-texte text-inverse hover:opacity-85`;
export const boutonSecondaire = `${bouton} border border-bordure bg-fond hover:bg-fond-survol`;
