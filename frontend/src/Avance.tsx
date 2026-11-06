/** La partie « Avancé » de la fiche d'un agent : l'API qui le fait travailler, ses benchmarks, ses statistiques
 * de travail et sa roadmap. Le reste de l'interface ne montre aucun nom de fournisseur d'IA.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Fournisseur } from "./api";
import { calculerNotes, cumuler, niveau, type Notes } from "./notes";
import Roadmap from "./Roadmap";
import { AGENTS, IconeAgent, ilYA, useJoueurs, type Role, type RoleBanc } from "./ui";

export const MODELES: Record<Fournisseur, { couleur: string; sigle: string }> = {
  claude: { couleur: "#d97757", sigle: "C" },
  deepseek: { couleur: "#4d6bfe", sigle: "DS" },
  gemini: { couleur: "#7c6cf2", sigle: "G" },
  openai: { couleur: "#10a37f", sigle: "GPT" },
};

export const NOMS_MODELES: Record<Fournisseur, string> = { claude: "Claude", deepseek: "DeepSeek", gemini: "Gemini", openai: "GPT" };

export function AvatarModele({ cle, petite }: { cle: Fournisseur; petite?: boolean }) {
  return (
    <span
      className={`inline-flex shrink-0 items-center justify-center rounded-full font-bold text-white ${
        petite ? "h-5 w-5 text-[8px]" : "h-9 w-9 text-[11px]"
      }`}
      style={{ background: MODELES[cle].couleur }}
    >
      {MODELES[cle].sigle}
    </span>
  );
}

export const useAffectations = () => useQuery({ queryKey: ["affectations"], queryFn: api.affectations });
export const useBanc = () => useQuery({ queryKey: ["banc"], queryFn: api.banc, refetchInterval: 10_000 });
export const useBenchmarks = () => useQuery({ queryKey: ["benchmarks"], queryFn: api.benchmarks, refetchInterval: 10 * 60_000 });

const REMPLACANTS: Exclude<Fournisseur, "claude">[] = ["deepseek", "gemini", "openai"];
const roleBanc = (f: Exclude<Fournisseur, "claude">) => `banc_${f}` as RoleBanc;
export const estBanc = (r: Role): r is RoleBanc => r.startsWith("banc_");

const ARTIFICIAL_ANALYSIS = "https://artificialanalysis.ai";

/** L'API qui joue ce joueur : celle choisie dans sa fiche (Claude par défaut), ou celle de son banc. */
export function useFournisseur(role: Role): Fournisseur {
  const affectations = useAffectations().data;
  if (estBanc(role)) return role.slice(5) as Fournisseur;
  return affectations?.[role] ?? "claude";
}

/** Notes de travail : les tâches du poste, ou celles de toute l'équipe pour l'entraîneur et le gardien. */
export function useNotesTaches(role: Role): Notes {
  const stats = useQuery({ queryKey: ["stats-agents"], queryFn: api.statsAgents, refetchInterval: 5000 });
  const banc = useBanc();
  const agent = role === "auto" || role === "relecture" || estBanc(role) ? null : role;
  const objectifs = useQuery({
    queryKey: ["objectifs", agent],
    queryFn: () => api.objectifs(agent!),
    enabled: agent !== null,
  });
  if (estBanc(role)) return calculerNotes(banc.data?.find((b) => `banc_${b.cle}` === role)?.stats, []);
  if (agent) return calculerNotes(stats.data?.[agent], objectifs.data);
  return calculerNotes(stats.data ? cumuler(Object.values(stats.data)) : undefined, []);
}

/** Les notes de la carte : les benchmarks de son API, ou à défaut ses notes de travail. */
export function useNotes(role: Role): Notes {
  const fournisseur = useFournisseur(role);
  const benchmarks = useBenchmarks().data?.fournisseurs[fournisseur];
  const taches = useNotesTaches(role);
  return benchmarks ? { note: benchmarks.note, attributs: benchmarks.attributs } : taches;
}

/** Choix de l'API d'un joueur : Claude, DeepSeek, Gemini ou GPT, avec la note de chacune. */
export function ChoixApi({ role }: { role: Role }) {
  const client = useQueryClient();
  const banc = useBanc();
  const benchmarks = useBenchmarks().data;
  const actuel = useFournisseur(role);
  const changer = useMutation({
    mutationFn: (modele: Fournisseur) => api.changerAffectation(role, modele),
    onSuccess: (donnees) => client.setQueryData(["affectations"], donnees),
  });
  return (
    <div className="border-b border-bordure px-4 py-2.5">
      <p className="mb-1.5 text-xs text-doux">API du joueur</p>
      <div className="grid grid-cols-2 gap-1.5">
        {banc.data?.map((b) => {
          const bench = benchmarks?.fournisseurs[b.cle];
          return (
            <button
              key={b.cle}
              onClick={() => changer.mutate(b.cle)}
              disabled={!b.disponible || changer.isPending || actuel === b.cle}
              title={b.disponible ? `${b.modele}${bench ? ` · ${bench.nom}` : ""}` : `${b.nom} : pas de clé d'API`}
              className={`flex items-center gap-2 rounded-lg border px-2 py-1.5 text-left text-[13px] transition-colors disabled:cursor-default ${
                actuel === b.cle ? "border-accent bg-accent-doux" : "border-bordure hover:border-bordure-forte"
              } ${b.disponible ? "" : "opacity-40"}`}
            >
              <AvatarModele cle={b.cle} petite />
              <span className="min-w-0 flex-1">
                <span className="block font-medium">{b.nom}</span>
                <span className="block truncate text-[11px] text-doux">{bench?.nom ?? b.modele}</span>
              </span>
              {bench && (
                <span className={`rounded px-1 text-xs font-bold tabular-nums ${PASTILLES[niveau(bench.note)]}`}>
                  {bench.note}
                </span>
              )}
            </button>
          );
        })}
      </div>
      {changer.error && <p className="mt-1.5 text-[13px] text-erreur">{changer.error.message}</p>}
    </div>
  );
}

/** Les benchmarks de l'API d'un joueur, attribut par attribut. */
export function Benchmarks({ fournisseur }: { fournisseur: Fournisseur }) {
  const benchmarks = useBenchmarks().data;
  const bench = benchmarks?.fournisseurs[fournisseur];
  if (!benchmarks?.configure) {
    return (
      <p className="p-4 text-sm text-doux">
        Ajoutez une clé gratuite Artificial Analysis (<code className="font-mono text-xs">ARTIFICIAL_ANALYSIS_KEY</code>)
        dans .env pour afficher les benchmarks des modèles. En attendant, les cartes montrent les stats de travail.
      </p>
    );
  }
  if (!bench) {
    return (
      <p className="p-4 text-sm text-doux">
        {benchmarks.maj_le
          ? `Modèle ${NOMS_MODELES[fournisseur]} introuvable chez Artificial Analysis : indiquez son slug dans AA_SLUG_${fournisseur.toUpperCase()}.`
          : "Benchmarks en cours de récupération…"}
      </p>
    );
  }
  return (
    <div className="flex-1 space-y-5 overflow-y-auto p-4">
      <p className="text-[13px] text-doux">
        <b className="text-texte">{bench.nom}</b> · rang parmi tous les modèles mesurés : 99 pour le meilleur, 40 pour
        le moins bon.
      </p>
      <Attributs attributs={bench.attributs} />
      <p className="text-xs text-doux">
        Source :{" "}
        <a href={`${ARTIFICIAL_ANALYSIS}/models/${bench.slug}`} target="_blank" rel="noreferrer" className="underline">
          Artificial Analysis
        </a>
        {benchmarks.maj_le && ` · mis à jour ${ilYA(benchmarks.maj_le)}`}
      </p>
    </div>
  );
}

export function Attributs({ attributs }: { attributs: Notes["attributs"] }) {
  return (
    <section className="space-y-3">
      {attributs.map((a) => (
        <div key={a.cle}>
          <div className="flex items-baseline justify-between gap-3 text-sm">
            <span className="shrink-0">
              <b className="tabular-nums">{a.valeur}</b> {a.libelle}
            </span>
            <span className="truncate text-xs text-doux">{a.detail}</span>
          </div>
          <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-fond-survol">
            <div
              className={`h-full rounded-full ${a.valeur >= 75 ? "bg-succes" : a.valeur >= 60 ? "bg-attente" : "bg-erreur"}`}
              style={{ width: `${a.valeur}%` }}
            />
          </div>
        </div>
      ))}
    </section>
  );
}

export const PASTILLES = {
  or: "bg-[#e6c35c] text-[#3b2a05]",
  argent: "bg-[#cbd5e1] text-[#1e293b]",
  bronze: "bg-[#c98a55] text-[#3b1f0a]",
};

export function Stats({ role, notes }: { role: Role; notes: Notes }) {
  const joueurs = useJoueurs();
  const stats = useQuery({ queryKey: ["stats-agents"], queryFn: api.statsAgents, refetchInterval: 5000 });
  const agent = role === "auto" || role === "relecture" || estBanc(role) ? null : role;
  const s = agent ? stats.data?.[agent] : stats.data && cumuler(Object.values(stats.data));
  const chiffres = [
    { libelle: role === "relecture" ? "Relectures" : "Tâches", valeur: role === "relecture" ? (s?.terminees ?? 0) : (s?.taches ?? 0) },
    { libelle: "Réussies", valeur: s?.terminees ?? 0 },
    { libelle: "Erreurs", valeur: s?.echecs ?? 0 },
    { libelle: "Approuvées", valeur: s?.approuvees ?? 0 },
  ];

  return (
    <div className="flex-1 space-y-6 overflow-y-auto p-4">
      {!agent && (
        <p className="text-[13px] text-doux">
          {role === "relecture"
            ? `${joueurs.relecture.nom} relit chaque livrable avant qu'il vous soit rendu : ses stats sont celles de toute l'équipe.`
            : "Le coach distribue les demandes : ses stats sont celles de toute l'équipe."}
        </p>
      )}

      <section className="space-y-3">
        {notes.attributs.map((a) => (
          <div key={a.cle}>
            <div className="flex items-baseline justify-between text-sm">
              <span>
                <b className="tabular-nums">{a.valeur}</b> {a.libelle}
              </span>
              <span className="text-xs text-doux">{a.detail}</span>
            </div>
            <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-fond-survol">
              <div
                className={`h-full rounded-full ${a.valeur >= 75 ? "bg-succes" : a.valeur >= 60 ? "bg-attente" : "bg-erreur"}`}
                style={{ width: `${a.valeur}%` }}
              />
            </div>
          </div>
        ))}
      </section>

      <section className="grid grid-cols-4 overflow-hidden rounded-lg border border-bordure">
        {chiffres.map((c, i) => (
          <div key={c.libelle} className={`p-3 ${i ? "border-l border-bordure" : ""}`}>
            <p className="text-xs text-doux">{c.libelle}</p>
            <p className="mt-0.5 text-xl font-semibold tabular-nums">{c.valeur}</p>
          </div>
        ))}
      </section>
      <p className="text-xs text-doux">{s?.derniere ? `Dernière activité ${ilYA(s.derniere)}` : "Pas encore de tâche."}</p>

      {role === "auto" && stats.data && (
        <section>
          <h2 className="mb-2 text-sm font-medium">Temps de jeu par joueur</h2>
          <ul className="space-y-2">
            {AGENTS.map((cle) => {
              const max = Math.max(1, ...AGENTS.map((a) => stats.data[a].taches));
              return (
                <li key={cle} className="flex items-center gap-2 text-sm">
                  <IconeAgent agent={cle} petite />
                  <span className="w-20 truncate">{joueurs[cle].nom}</span>
                  <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-fond-survol">
                    <div className="h-full rounded-full bg-accent" style={{ width: `${(stats.data[cle].taches / max) * 100}%` }} />
                  </div>
                  <span className="w-6 text-right text-xs text-doux tabular-nums">{stats.data[cle].taches}</span>
                </li>
              );
            })}
          </ul>
        </section>
      )}

      {agent && <Roadmap agent={agent} />}
    </div>
  );
}
