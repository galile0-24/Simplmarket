import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, estActif, type Job, type Statut } from "./api";
import { PastilleStatut, boutonPrincipal, couleurPod, duree, ilYA, useNoms } from "./ui";

/** Vue de démo pour l'équipe cloud : quel pod a traité quelle étape, reprises après panne, test de charge. */
export default function Supervision() {
  const client = useQueryClient();
  const jobs = useQuery({
    queryKey: ["jobs"],
    queryFn: api.jobs,
    refetchInterval: (r) => (r.state.data?.some((j) => estActif(j.statut)) ? 2000 : 10000),
  });
  const lot = useMutation({
    mutationFn: () => api.lot(20),
    onSuccess: () => client.invalidateQueries({ queryKey: ["jobs"] }),
  });
  const compte = (...s: Statut[]) => jobs.data?.filter((j) => s.includes(j.statut)).length ?? 0;
  const pods = new Set(jobs.data?.flatMap((j) => j.etapes.map((e) => e.pod)));
  const erreur = lot.error ?? jobs.error;

  const indicateurs = [
    { libelle: "En file ou en cours", valeur: compte("en_attente", "en_cours") },
    { libelle: "Prêtes", valeur: compte("termine") },
    { libelle: "Erreurs", valeur: compte("echec") },
    { libelle: "Pods workers actifs", valeur: pods.size },
  ];

  return (
    <div className="flex-1 overflow-y-auto bg-fond-doux">
      <div className="mx-auto max-w-5xl space-y-6 px-4 py-10">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h1 className="text-3xl font-semibold tracking-tighter">Supervision</h1>
            <p className="mt-2 text-doux">Les 50 dernières tâches et le pod qui a exécuté chaque étape du graphe.</p>
          </div>
          <button onClick={() => lot.mutate()} disabled={lot.isPending} className={boutonPrincipal}>
            Test de charge · 20 tâches
          </button>
        </div>
        {erreur && <p className="text-sm text-erreur">{erreur.message}</p>}

        <div className="grid grid-cols-2 overflow-hidden rounded-lg border border-bordure bg-fond sm:grid-cols-4">
          {indicateurs.map((i, n) => (
            <div
              key={i.libelle}
              className={`p-4 ${n % 2 ? "border-l" : ""} ${n >= 2 ? "border-t sm:border-t-0" : ""} ${
                n === 2 ? "sm:border-l" : ""
              } border-bordure`}
            >
              <p className="text-[13px] text-doux">{i.libelle}</p>
              <p className="mt-1 text-2xl font-semibold tracking-tight tabular-nums">{i.valeur}</p>
            </div>
          ))}
        </div>

        <ul className="divide-y divide-bordure overflow-hidden rounded-lg border border-bordure bg-fond">
          {jobs.data?.map((job) => <Ligne key={job.id} job={job} />)}
          {jobs.data?.length === 0 && <li className="p-6 text-center text-sm text-doux">Aucune tâche pour l'instant.</li>}
        </ul>
      </div>
    </div>
  );
}

function Ligne({ job }: { job: Job }) {
  const { courts } = useNoms();
  const fin = job.etapes.at(-1);
  return (
    <li className="grid gap-x-6 gap-y-2 px-4 py-3 text-sm sm:grid-cols-[minmax(0,1fr)_110px_minmax(0,1.2fr)_110px] sm:items-center">
      <div className="min-w-0">
        <p className="truncate font-medium">{job.demande}</p>
        <p className="mt-0.5 text-[13px] text-doux">
          {courts[job.agent]}
          {job.tentatives > 1 && <span> · reprise ×{job.tentatives - 1}</span>}
        </p>
      </div>
      <div>
        <PastilleStatut statut={job.statut} />
        {fin && job.etapes[0] && (
          <p className="mt-0.5 font-mono text-xs text-doux">{duree(job.etapes[0].debut, fin.fin)}</p>
        )}
      </div>
      <div className="flex min-w-0 flex-wrap gap-1.5 font-mono text-xs text-doux">
        <span className="rounded border border-bordure px-1.5 py-0.5">api {job.pod_api}</span>
        {job.etapes.map((e) => (
          <span key={e.nom} title={e.nom} className="flex items-center gap-1.5 rounded border border-bordure px-1.5 py-0.5">
            <span className={`h-1.5 w-1.5 rounded-full ${couleurPod(e.pod)}`} />
            {e.pod}
          </span>
        ))}
      </div>
      <p className="text-[13px] text-doux sm:text-right">{ilYA(job.cree_le)}</p>
      {job.erreur && <p className="text-xs text-erreur sm:col-span-4">{job.erreur}</p>}
    </li>
  );
}
