import type { ChoixAgent, Statut } from "./api";

export const NOMS_AGENTS: Record<ChoixAgent, string> = {
  auto: "Superviseur",
  contenu: "Agent Contenu",
  seo: "Agent SEO",
  ads: "Agent Publicité",
  veille: "Agent Veille marché",
  social: "Agent Réseaux sociaux",
  reporting: "Agent Reporting",
};

export const COURTS_AGENTS: Record<ChoixAgent, string> = {
  auto: "Auto",
  contenu: "Contenu",
  seo: "SEO",
  ads: "Publicité",
  veille: "Veille",
  social: "Réseaux sociaux",
  reporting: "Reporting",
};

const LETTRES: Record<ChoixAgent, string> = {
  auto: "✦",
  contenu: "Co",
  seo: "Se",
  ads: "Pu",
  veille: "Ve",
  social: "Rs",
  reporting: "Rp",
};

export function IconeAgent({ agent, petite }: { agent: ChoixAgent; petite?: boolean }) {
  return (
    <span
      className={`inline-flex shrink-0 items-center justify-center rounded-full border border-bordure bg-fond-doux font-mono font-medium text-doux ${
        petite ? "h-5 w-5 text-[9px]" : "h-7 w-7 text-[11px]"
      }`}
    >
      {LETTRES[agent] ?? LETTRES.auto}
    </span>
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
