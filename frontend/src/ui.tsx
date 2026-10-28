import type { ChoixAgent } from "./api";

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

const STYLES_AGENTS: Record<ChoixAgent, { lettre: string; classes: string }> = {
  auto: { lettre: "★", classes: "bg-encre text-white" },
  contenu: { lettre: "C", classes: "bg-orange-100 text-orange-800" },
  seo: { lettre: "S", classes: "bg-emerald-100 text-emerald-800" },
  ads: { lettre: "P", classes: "bg-sky-100 text-sky-800" },
  veille: { lettre: "V", classes: "bg-violet-100 text-violet-800" },
  social: { lettre: "R", classes: "bg-pink-100 text-pink-800" },
  reporting: { lettre: "K", classes: "bg-amber-100 text-amber-800" },
};

export function IconeAgent({ agent, petite }: { agent: ChoixAgent; petite?: boolean }) {
  const style = STYLES_AGENTS[agent] ?? STYLES_AGENTS.auto;
  return (
    <span
      className={`inline-flex shrink-0 items-center justify-center rounded-md font-semibold ${style.classes} ${
        petite ? "h-5 w-5 text-[10px]" : "h-8 w-8 text-sm"
      }`}
    >
      {style.lettre}
    </span>
  );
}

export function Logo() {
  // Quatre carrés en dégradé, comme une enseigne d'agence.
  return (
    <span className="grid h-6 w-6 grid-cols-2 gap-0.5" aria-hidden>
      <span className="rounded-[2px] bg-yellow-400" />
      <span className="rounded-[2px] bg-orange-400" />
      <span className="rounded-[2px] bg-orange-500" />
      <span className="rounded-[2px] bg-accent" />
    </span>
  );
}

// Une couleur stable par pod, pour voir d'un coup d'œil quel worker a traité quoi.
const COULEURS_POD = ["bg-sky-500", "bg-violet-500", "bg-pink-500", "bg-teal-500", "bg-orange-500", "bg-lime-600"];
export function couleurPod(pod: string) {
  let h = 0;
  for (const c of pod) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return COULEURS_POD[h % COULEURS_POD.length];
}

export function duree(debut: string, fin: string) {
  const s = (new Date(fin).getTime() - new Date(debut).getTime()) / 1000;
  return s < 60 ? `${s.toFixed(1)} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`;
}
