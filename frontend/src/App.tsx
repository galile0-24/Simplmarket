import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Format, type Job, type Statut } from "./api";

const FORMATS: Record<Format, string> = {
  linkedin: "Post LinkedIn",
  tweet: "Tweet",
  email: "Email de prospection",
};

const STATUTS: Record<Statut, { libelle: string; classes: string }> = {
  en_attente: { libelle: "En attente", classes: "bg-slate-100 text-slate-700" },
  en_cours: { libelle: "En cours", classes: "bg-amber-100 text-amber-800" },
  termine: { libelle: "Terminé", classes: "bg-emerald-100 text-emerald-800" },
  echec: { libelle: "Échec", classes: "bg-red-100 text-red-800" },
};

const ETAPES = ["recherche", "redaction", "relecture"];

// Une couleur stable par pod, pour voir d'un coup d'œil quel worker a traité quoi.
const COULEURS_POD = ["bg-sky-500", "bg-violet-500", "bg-pink-500", "bg-teal-500", "bg-orange-500", "bg-lime-600"];
function couleurPod(pod: string) {
  let h = 0;
  for (const c of pod) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return COULEURS_POD[h % COULEURS_POD.length];
}

const estActif = (job: Job) => job.statut === "en_attente" || job.statut === "en_cours";

export default function App() {
  const client = useQueryClient();
  const info = useQuery({ queryKey: ["info"], queryFn: api.info });
  const jobs = useQuery({
    queryKey: ["jobs"],
    queryFn: api.jobs,
    // Interroge l'API toutes les 2 s tant qu'une tâche n'est pas finie.
    refetchInterval: (requete) => (requete.state.data?.some(estActif) ? 2000 : false),
  });
  const rafraichir = () => client.invalidateQueries({ queryKey: ["jobs"] });

  const [sujet, setSujet] = useState("");
  const [format, setFormat] = useState<Format>("linkedin");
  const creer = useMutation({
    mutationFn: () => api.creer(sujet, format),
    onSuccess: () => {
      setSujet("");
      rafraichir();
    },
  });
  const lot = useMutation({ mutationFn: () => api.lot(20, format), onSuccess: rafraichir });

  const compte = (s: Statut) => jobs.data?.filter((j) => j.statut === s).length ?? 0;
  const erreur = creer.error ?? lot.error ?? jobs.error;

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-4xl flex-wrap items-center justify-between gap-2 px-4 py-4">
          <h1 className="text-lg font-semibold">Pilote agence marketing</h1>
          {info.data && (
            <p className="text-sm text-slate-500">
              API servie par <code className="font-mono">{info.data.pod}</code> · génération{" "}
              {info.data.generateur === "simule" ? "simulée" : info.data.modele}
            </p>
          )}
        </div>
      </header>

      <main className="mx-auto max-w-4xl space-y-6 px-4 py-6">
        <form
          className="space-y-3 rounded-lg border border-slate-200 bg-white p-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (sujet.trim().length >= 3) creer.mutate();
          }}
        >
          <label className="block text-sm font-medium" htmlFor="sujet">
            Sujet du contenu
          </label>
          <textarea
            id="sujet"
            className="w-full rounded-md border border-slate-300 p-2 text-sm"
            rows={2}
            placeholder="Le lancement de notre outil de facturation pour les PME"
            value={sujet}
            onChange={(e) => setSujet(e.target.value)}
          />
          <div className="flex flex-wrap items-center gap-2">
            <select
              className="rounded-md border border-slate-300 p-2 text-sm"
              value={format}
              onChange={(e) => setFormat(e.target.value as Format)}
            >
              {Object.entries(FORMATS).map(([valeur, libelle]) => (
                <option key={valeur} value={valeur}>
                  {libelle}
                </option>
              ))}
            </select>
            <button
              type="submit"
              disabled={creer.isPending || sujet.trim().length < 3}
              className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-40"
            >
              Générer
            </button>
            <button
              type="button"
              onClick={() => lot.mutate()}
              disabled={lot.isPending}
              className="ml-auto rounded-md border border-slate-300 px-4 py-2 text-sm disabled:opacity-40"
            >
              Test de charge (20 tâches)
            </button>
          </div>
          {erreur && <p className="text-sm text-red-700">{erreur.message}</p>}
        </form>

        <div className="flex flex-wrap gap-2 text-sm">
          {(Object.keys(STATUTS) as Statut[]).map((s) => (
            <span key={s} className={`rounded-full px-3 py-1 ${STATUTS[s].classes}`}>
              {STATUTS[s].libelle} : {compte(s)}
            </span>
          ))}
        </div>

        <ul className="space-y-3">
          {jobs.data?.map((job) => <CarteJob key={job.id} job={job} />)}
          {jobs.data?.length === 0 && <li className="text-sm text-slate-500">Aucune tâche pour l'instant.</li>}
        </ul>
      </main>
    </div>
  );
}

function CarteJob({ job }: { job: Job }) {
  const statut = STATUTS[job.statut];
  return (
    <li className="space-y-3 rounded-lg border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="font-medium">{job.sujet}</p>
          <p className="text-xs text-slate-500">
            {FORMATS[job.format]} · reçue par <code className="font-mono">{job.pod_api}</code>
          </p>
        </div>
        <div className="flex items-center gap-2">
          {job.tentatives > 1 && (
            <span className="rounded-full bg-indigo-100 px-2 py-0.5 text-xs text-indigo-800">
              reprise ×{job.tentatives - 1}
            </span>
          )}
          <span className={`rounded-full px-2 py-0.5 text-xs ${statut.classes}`}>{statut.libelle}</span>
        </div>
      </div>

      <ol className="flex flex-wrap gap-2 text-xs">
        {ETAPES.map((nom) => {
          const etape = job.etapes.find((e) => e.nom === nom);
          return (
            <li
              key={nom}
              className={`flex items-center gap-1.5 rounded-md border px-2 py-1 ${
                etape ? "border-slate-300" : "border-dashed border-slate-200 text-slate-400"
              }`}
            >
              {etape && <span className={`h-2 w-2 rounded-full ${couleurPod(etape.pod)}`} />}
              {nom}
              {etape && <code className="font-mono text-slate-500">{etape.pod}</code>}
            </li>
          );
        })}
      </ol>

      {job.resultat && (
        <p className="whitespace-pre-wrap rounded-md bg-slate-50 p-3 text-sm">{job.resultat}</p>
      )}
      {job.erreur && <p className="text-sm text-red-700">{job.erreur}</p>}
    </li>
  );
}
