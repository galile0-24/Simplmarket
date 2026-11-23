import { createContext, useContext, useEffect, useId, useMemo, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type Catalogue, type ChoixAgent, type CleRole, type Profil, type Statut, type Theme } from "./api";

/** Les trois places du banc de renfort (une par modèle de secours). */
export type RoleBanc = "banc_deepseek" | "banc_gemini" | "banc_openai";

/** Les rôles internes : le coordinateur, les six agents, la relecture et le renfort. */
export type Role = ChoixAgent | "relecture" | RoleBanc;

export const AGENTS: Exclude<ChoixAgent, "auto">[] = ["contenu", "seo", "ads", "veille", "social", "reporting"];

/** Le métier de chaque rôle, en clair : identique dans tous les thèmes, toujours affiché. */
export const METIERS: Record<Role, { court: string; clair: string }> = {
  auto: { court: "Coordination", clair: "Coordination : répartir vos demandes" },
  contenu: { court: "Contenu", clair: "Contenu : articles et newsletters" },
  seo: { court: "SEO", clair: "SEO : être mieux trouvé sur Google" },
  ads: { court: "Publicité", clair: "Publicité : attirer de nouveaux clients" },
  veille: { court: "Veille", clair: "Veille : surveiller la concurrence" },
  social: { court: "Réseaux sociaux", clair: "Réseaux sociaux : publier régulièrement" },
  reporting: { court: "Résultats", clair: "Résultats : comprendre vos chiffres" },
  relecture: { court: "Relecture", clair: "Relecture : vérifier chaque livrable" },
  banc_deepseek: { court: "Renfort", clair: "Renfort : remplacer un expert indisponible" },
  banc_gemini: { court: "Renfort", clair: "Renfort : remplacer un expert indisponible" },
  banc_openai: { court: "Renfort", clair: "Renfort : remplacer un expert indisponible" },
};

/** Rôle interne -> clé de rôle des thèmes. */
export const ROLE_THEME: Record<Role, CleRole> = {
  auto: "supervisor",
  contenu: "content",
  seo: "seo",
  ads: "ads",
  veille: "market_watch",
  social: "social",
  reporting: "reporting",
  relecture: "reviewer",
  banc_deepseek: "bench",
  banc_gemini: "bench",
  banc_openai: "bench",
};

/** Un rôle tel qu'affiché dans le thème du client. */
export interface JoueurAffiche {
  // Personnage du thème (« Camille ») et son intitulé (« Pâtissière »).
  nom: string;
  titre: string;
  // Métier en clair, indépendant du thème.
  poste: string;
  metier: string;
  // Ce que ce rôle fait pour le client.
  devise: string;
  symbole: string;
  couleur: string;
  secondaire: string;
  encre: string;
  motif: "uni" | "rayures" | "damier";
  alt: string;
  photo?: string;
  club?: string;
}

interface ContexteTheme {
  theme: Theme;
  catalogue: Catalogue;
  profil: Profil;
  joueurs: Record<Role, JoueurAffiche>;
}

const Contexte = createContext<ContexteTheme | null>(null);

function habiller(theme: Theme): Record<Role, JoueurAffiche> {
  return Object.fromEntries(
    (Object.keys(ROLE_THEME) as Role[]).map((role) => {
      const r = theme.roles[ROLE_THEME[role]];
      const joueur: JoueurAffiche = {
        nom: r.persona_name,
        titre: r.title,
        poste: METIERS[role].court,
        metier: METIERS[role].clair,
        devise: r.tagline,
        ...r.avatar,
      };
      return [role, joueur];
    }),
  ) as Record<Role, JoueurAffiche>;
}

/** Fournit à toute l'interface l'habillage du client : thème choisi, personnages, vocabulaire. */
export function FournisseurJoueurs({ children }: { children: ReactNode }) {
  const catalogue = useQuery({ queryKey: ["themes"], queryFn: api.themes, staleTime: Infinity });
  const profil = useQuery({
    queryKey: ["marque"],
    queryFn: api.marque,
    // Le logo et la couleur sont lus sur le site en arrière-plan ; on arrête d'attendre au bout d'une minute.
    refetchInterval: (r) => (r.state.data?.identite_en_cours && r.state.dataUpdateCount < 20 ? 3000 : false),
  });
  const couleur = profil.data?.couleur;
  useEffect(() => {
    if (!couleur) return;
    const racine = document.documentElement;
    racine.style.setProperty("--accent", couleur);
    racine.dataset.marque = "";
    // Déconnexion ou changement de compte : la page publique retrouve ses couleurs.
    return () => {
      racine.style.removeProperty("--accent");
      delete racine.dataset.marque;
    };
  }, [couleur]);
  const themeId = profil.data?.theme_id;
  // L'équipe de la semaine (vrais joueurs) n'habille que le thème football.
  const semaine = useQuery({
    queryKey: ["semaine"],
    queryFn: api.semaine,
    enabled: themeId === "football",
    refetchInterval: (r) => (r.state.data?.statut === "en_cours" ? 5000 : 10 * 60_000),
  });

  const valeur = useMemo<ContexteTheme | null>(() => {
    if (!catalogue.data || !profil.data) return null;
    const theme =
      catalogue.data.themes.find((t) => t.id === profil.data.theme_id) ??
      catalogue.data.themes.find((t) => t.id === catalogue.data.defaut)!;
    const joueurs = habiller(theme);
    if (theme.id === "football") {
      for (const r of semaine.data?.joueurs ?? []) {
        if (r.role in joueurs) joueurs[r.role as Role] = { ...joueurs[r.role as Role], nom: r.nom, photo: r.photo, club: r.club };
      }
    }
    return { theme, catalogue: catalogue.data, profil: profil.data, joueurs };
  }, [catalogue.data, profil.data, semaine.data]);

  if (!valeur) {
    const erreur = catalogue.error ?? profil.error;
    return (
      <div className="flex h-dvh items-center justify-center p-6 text-center text-sm text-doux">
        {erreur
          ? "Impossible de charger votre équipe pour le moment. Vérifiez que l'application est lancée, puis rechargez la page."
          : "Chargement de votre équipe…"}
      </div>
    );
  }
  return <Contexte.Provider value={valeur}>{children}</Contexte.Provider>;
}

function useContexte(): ContexteTheme {
  const valeur = useContext(Contexte);
  if (!valeur) throw new Error("FournisseurJoueurs manquant");
  return valeur;
}

export const useJoueurs = () => useContexte().joueurs;
export const useTheme = () => useContexte();

/** Noms longs (« Camille · Contenu ») et courts (« Camille ») de chaque rôle. */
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

const TAILLES = { petite: "h-5 w-5", normale: "h-7 w-7", moyenne: "h-10 w-10", grande: "h-16 w-16" };

/** Avatar du rôle dans le thème : pastille dessinée (couleurs, motif, symbole) ou photo. */
export function IconeAgent({
  agent,
  petite,
  taille = petite ? "petite" : "normale",
  className,
}: {
  agent: Role;
  petite?: boolean;
  taille?: keyof typeof TAILLES;
  className?: string;
}) {
  const id = useId();
  const j = useJoueurs()[agent];
  if (j.photo) {
    return (
      <img
        src={j.photo}
        alt={`${j.nom}, ${j.titre}`}
        className={`shrink-0 rounded-full bg-white object-cover ring-1 ring-black/10 ${className ?? TAILLES[taille]}`}
      />
    );
  }
  const marque = j.symbole;
  return (
    <svg viewBox="0 0 40 40" aria-label={j.alt} role="img" className={`shrink-0 ${className ?? TAILLES[taille]}`}>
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
    <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden className="text-accent">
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
  "inline-flex h-10 items-center justify-center gap-2 rounded-full px-5 text-sm font-medium transition-all duration-200 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-40";
export const boutonPrincipal = `${bouton} bg-accent text-white shadow-[0_8px_20px_-10px_var(--accent-ombre)] hover:-translate-y-px hover:bg-accent-fort hover:shadow-[0_12px_24px_-10px_var(--accent-ombre)]`;
export const boutonSecondaire = `${bouton} border border-bordure bg-fond text-accent hover:bg-accent-doux/50`;
