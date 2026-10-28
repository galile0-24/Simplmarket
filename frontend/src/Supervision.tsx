import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, estActif, type Job, type Statut } from "./api";
import { IconeAgent, NOMS_AGENTS, couleurPod } from "./ui";

const STATUTS: Record<Statut, { libelle: string; classes: string }> = {
  en_attente: { libelle: "En attente", classes: "bg-stone-100 text-stone-700" },
  en_cours: { libelle: "En cours", classes: "bg-amber-100 text-amber-800" },
  termine: { libelle: "Terminé", classes: "bg-emerald-100 text-emerald-800" },
  echec: { libelle: "Échec", classes: "bg-red-100 text-red-800" },
};

/** Vue de démo pour l'équipe cloud : quel pod a traité quelle étape, reprises après panne, test de charge. */
export default function Supervision() {
  const client = useQueryClient();
  const jobs = useQuery({
    queryKey: ["jobs"],
    queryFn: api.jobs,
    refetchInterval: (r) => (r.state.data?.some((j) => estActif(j.statut)) ? 2000 : false),
  });
  const lot = useMutation({
    mutationFn: () => api.lot(20),
    onSuccess: () => client.invalidateQueries({ queryKey: ["jobs"] }),
  });
  const compte = (s: Statut) => jobs.data?.filter((j) => j.statut === s).length ?? 0;
  const pods = new Set(jobs.data?.flatMap((j) => j.etapes.map((e) => e.pod)));

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="mx-auto max-w-4xl space-y-6 px-4 py-10">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">Supervision cloud</h1>
            <p className="mt-1 text-sm text-gris">
              Les 50 dernières tâches, et le pod worker qui a exécuté chaque étape du graphe.
            </p>
          </div>
          <button
            onClick={() => lot.mutate()}
            disabled={lot.isPending}
            className="rounded-lg bg-encre px-4 py-2 text-sm font-medium text-white disabled:opacity-40"
          >
            Test de charge (20 tâches)
          </button>
        </div>
        {(lot.error ?? jobs.error) && <p className="text-sm text-red-700">{(lot.error ?? jobs.error)?.message}</p>}

        <div className="flex flex-wrap gap-2 text-sm">
          {(Object.keys(STATUTS) as Statut[]).map((s) => (
            <span key={s} className={`rounded-full px-3 py-1 ${STATUTS[s].classes}`}>
              {STATUTS[s].libelle} : {compte(s)}
            </span>
          ))}
          <span className="rounded-full bg-white px-3 py-1 ring-1 ring-bordure">Pods workers vus : {pods.size}</span>
        </div>

        <ul className="space-y-2">
          {jobs.data?.map((job) => <Ligne key={job.id} job={job} />)}
          {jobs.data?.length === 0 && <li className="text-sm text-gris">Aucune tâche pour l'instant.</li>}
        </ul>
      </div>
    </div>
  );
}

function Ligne({ job }: { job: Job }) {
  const statut = STATUTS[job.statut];
  return (
    <li className="space-y-2 rounded-xl border border-bordure bg-white p-3">
      <div className="flex flex-wrap items-center gap-2">
        <IconeAgent agent={job.agent} petite />
        <p className="min-w-0 flex-1 truncate text-sm font-medium">{job.demande}</p>
        {job.tentatives > 1 && (
          <span className="rounded-full bg-indigo-100 px-2 py-0.5 text-xs text-indigo-800">reprise ×{job.tentatives - 1}</span>
        )}
        <span className={`rounded-full px-2 py-0.5 text-xs ${statut.classes}`}>{statut.libelle}</span>
      </div>
      <ol className="flex flex-wrap gap-1.5 text-xs">
        <li className="rounded-md border border-bordure px-2 py-0.5 text-gris">
          API <code className="font-mono">{job.pod_api}</code>
        </li>
        {job.etapes.map((e) => (
          <li key={e.nom} className="flex items-center gap-1.5 rounded-md border border-bordure px-2 py-0.5">
            <span className={`h-2 w-2 rounded-full ${couleurPod(e.pod)}`} />
            {e.nom === "superviseur" || e.nom === "relecture" ? e.nom : NOMS_AGENTS[job.agent]}
            <code className="font-mono text-gris">{e.pod}</code>
          </li>
        ))}
      </ol>
      {job.erreur && <p className="text-xs text-red-700">{job.erreur}</p>}
    </li>
  );
}
