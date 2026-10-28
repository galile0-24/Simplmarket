import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api, estActif, type ChoixAgent, type Job } from "./api";
import { COURTS_AGENTS, IconeAgent, NOMS_AGENTS, couleurPod, duree } from "./ui";

const CHOIX: ChoixAgent[] = ["auto", "contenu", "seo", "ads", "veille", "social", "reporting"];

export default function Conversation({
  conversationId,
  onCreee,
}: {
  conversationId: string | null;
  onCreee: (id: string) => void;
}) {
  const client = useQueryClient();
  const [agent, setAgent] = useState<ChoixAgent>("auto");
  const agents = useQuery({ queryKey: ["agents"], queryFn: api.agents });
  const jobs = useQuery({
    queryKey: ["conversation", conversationId],
    queryFn: () => api.conversation(conversationId!),
    enabled: conversationId !== null,
    // Interroge l'API toutes les 1,5 s tant qu'un agent travaille.
    refetchInterval: (r) => (r.state.data?.some((j) => estActif(j.statut)) ? 1500 : false),
  });
  const envoyer = useMutation({
    mutationFn: (demande: string) => api.creer(demande, agent, conversationId),
    onSuccess: (job) => {
      client.invalidateQueries({ queryKey: ["conversations"] });
      if (conversationId === null) onCreee(job.conversation_id);
      else client.invalidateQueries({ queryKey: ["conversation", conversationId] });
    },
  });

  const fin = useRef<HTMLDivElement>(null);
  const nombreEtapes = jobs.data?.reduce((n, j) => n + j.etapes.length + (j.resultat ? 1 : 0), 0);
  useEffect(() => {
    // Accolades obligatoires : scrollIntoView renvoie une promesse dans les navigateurs récents.
    fin.current?.scrollIntoView({ behavior: "smooth" });
  }, [jobs.data?.length, nombreEtapes]);

  const occupe = envoyer.isPending || !!jobs.data?.some((j) => estActif(j.statut));
  const saisie = (
    <Saisie
      agent={agent}
      setAgent={setAgent}
      occupe={occupe}
      onEnvoyer={(texte) => envoyer.mutate(texte)}
      erreur={envoyer.error?.message}
    />
  );

  if (conversationId === null) {
    const exemples = (agent === "auto" ? agents.data : agents.data?.filter((a) => a.cle === agent)) ?? [];
    return (
      <div className="flex flex-1 flex-col items-center justify-center overflow-y-auto px-4 py-10">
        <div className="w-full max-w-3xl">
          <h1 className="text-center text-3xl font-semibold tracking-tight md:text-4xl">
            Que doit faire votre <span className="text-accent">agence</span> aujourd'hui ?
          </h1>
          <p className="mt-3 text-center text-gris">
            Six agents IA spécialisés : contenu, SEO, publicité, veille, réseaux sociaux et reporting.
          </p>
          <div className="mt-8">{saisie}</div>
          <div className="mt-6 grid gap-3 sm:grid-cols-2">
            {exemples
              .flatMap((a) => a.exemples.slice(0, agent === "auto" ? 1 : 2).map((ex) => ({ a, ex })))
              .map(({ a, ex }) => (
                <button
                  key={ex}
                  onClick={() => envoyer.mutate(ex)}
                  disabled={envoyer.isPending}
                  className="flex items-start gap-3 rounded-xl border border-bordure bg-white p-3 text-left text-sm hover:border-accent"
                >
                  <IconeAgent agent={a.cle} petite />
                  <span>
                    <span className="block text-xs font-medium text-gris">{a.nom}</span>
                    {ex}
                  </span>
                </button>
              ))}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex-1 overflow-y-auto">
        <div className="mx-auto max-w-3xl space-y-8 px-4 py-8">
          {jobs.data?.map((job) => <Echange key={job.id} job={job} />)}
          {jobs.isLoading && <p className="text-gris">Chargement…</p>}
          <div ref={fin} />
        </div>
      </div>
      <div className="mx-auto w-full max-w-3xl px-4 pb-4">{saisie}</div>
    </div>
  );
}

function Saisie({
  agent,
  setAgent,
  occupe,
  onEnvoyer,
  erreur,
}: {
  agent: ChoixAgent;
  setAgent: (a: ChoixAgent) => void;
  occupe: boolean;
  onEnvoyer: (texte: string) => void;
  erreur?: string;
}) {
  const [texte, setTexte] = useState("");
  const valide = texte.trim().length >= 3 && !occupe;
  const envoyer = () => {
    if (!valide) return;
    onEnvoyer(texte.trim());
    setTexte("");
  };
  return (
    <div>
      <div className="rounded-2xl border border-bordure bg-white p-3 shadow-[0_2px_12px_rgba(28,25,23,0.06)] focus-within:border-accent">
        <textarea
          rows={2}
          value={texte}
          onChange={(e) => setTexte(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              envoyer();
            }
          }}
          placeholder="Demandez un article, un audit SEO, une campagne… (collez aussi vos chiffres)"
          className="max-h-60 w-full resize-none bg-transparent px-1 text-[15px] outline-none placeholder:text-gris/70"
        />
        <div className="mt-2 flex items-center gap-2">
          <div className="flex flex-wrap gap-1">
            {CHOIX.map((cle) => (
              <button
                key={cle}
                onClick={() => setAgent(cle)}
                className={`rounded-full border px-2.5 py-1 text-xs ${
                  agent === cle
                    ? "border-accent bg-accent/10 font-medium text-accent-fonce"
                    : "border-bordure text-gris hover:border-gris"
                }`}
              >
                {COURTS_AGENTS[cle]}
              </button>
            ))}
          </div>
          <button
            onClick={envoyer}
            disabled={!valide}
            aria-label="Envoyer"
            className="ml-auto flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-accent text-white hover:bg-accent-fonce disabled:bg-bordure"
          >
            ↑
          </button>
        </div>
      </div>
      {erreur && <p className="mt-2 text-sm text-red-700">{erreur}</p>}
    </div>
  );
}

function Echange({ job }: { job: Job }) {
  const client = useQueryClient();
  const [copie, setCopie] = useState(false);
  const approuver = useMutation({
    mutationFn: () => api.approuver(job.id),
    onSuccess: () => client.invalidateQueries({ queryKey: ["conversation", job.conversation_id] }),
  });
  const nomAgent = NOMS_AGENTS[job.agent];

  return (
    <div className="space-y-4">
      <div className="flex justify-end">
        <p className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-sable px-4 py-2.5 text-[15px]">
          {job.demande}
        </p>
      </div>

      <div className="flex gap-3">
        <IconeAgent agent={job.agent} />
        <div className="min-w-0 flex-1 space-y-3">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="font-medium">{nomAgent}</span>
            {job.tentatives > 1 && (
              <span className="rounded-full bg-indigo-100 px-2 py-0.5 text-xs text-indigo-800">
                reprise ×{job.tentatives - 1}
              </span>
            )}
            {job.approuve && (
              <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-xs text-emerald-800">✓ Approuvé</span>
            )}
          </div>

          <Etapes job={job} />

          {estActif(job.statut) && (
            <p className="animate-pulse text-sm text-gris">
              {job.etapes.length === 0
                ? "Le superviseur analyse la demande…"
                : job.etapes.length === 1
                  ? `L'${nomAgent} travaille…`
                  : "L'agent Relecture vérifie le livrable…"}
            </p>
          )}

          {job.resultat && (
            <>
              <div className="markdown">
                <Markdown remarkPlugins={[remarkGfm]}>{job.resultat}</Markdown>
              </div>
              <div className="flex gap-2 text-xs">
                <button
                  onClick={() => {
                    navigator.clipboard.writeText(job.resultat ?? "");
                    setCopie(true);
                    setTimeout(() => setCopie(false), 1500);
                  }}
                  className="rounded-md border border-bordure px-2.5 py-1 hover:border-gris"
                >
                  {copie ? "Copié" : "Copier"}
                </button>
                {!job.approuve && (
                  <button
                    onClick={() => approuver.mutate()}
                    disabled={approuver.isPending}
                    className="rounded-md border border-accent px-2.5 py-1 text-accent-fonce hover:bg-accent/10"
                  >
                    Approuver le livrable
                  </button>
                )}
              </div>
            </>
          )}
          {job.erreur && <p className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{job.erreur}</p>}
        </div>
      </div>
    </div>
  );
}

function Etapes({ job }: { job: Job }) {
  const [ouvert, setOuvert] = useState(false);
  const attendues = ["superviseur", job.agent === "auto" ? "agent" : job.agent, "relecture"];
  const libelle = (nom: string) =>
    nom === "superviseur" ? "Superviseur" : nom === "relecture" ? "Relecture" : NOMS_AGENTS[job.agent];

  return (
    <div className="rounded-xl border border-bordure bg-white/60 text-xs">
      <button onClick={() => setOuvert(!ouvert)} className="flex w-full flex-wrap items-center gap-1.5 px-3 py-2">
        {attendues.map((nom, i) => {
          const etape = job.etapes[i];
          return (
            <span key={nom} className="flex items-center gap-1.5">
              {i > 0 && <span className="text-gris">→</span>}
              <span
                className={`flex items-center gap-1.5 rounded-md px-2 py-0.5 ${
                  etape ? "bg-sable" : "border border-dashed border-bordure text-gris"
                }`}
              >
                {etape && <span className={`h-2 w-2 rounded-full ${couleurPod(etape.pod)}`} />}
                {libelle(nom)}
              </span>
            </span>
          );
        })}
        <span className="ml-auto text-gris">{ouvert ? "Masquer" : "Détails"}</span>
      </button>
      {ouvert && (
        <ol className="space-y-3 border-t border-bordure px-3 py-3">
          {job.etapes.map((e) => (
            <li key={e.nom}>
              <p className="text-gris">
                <span className="font-medium text-encre">{libelle(e.nom)}</span> · pod{" "}
                <code className="font-mono">{e.pod}</code> · {duree(e.debut, e.fin)}
              </p>
              {e.nom !== "relecture" && (
                <div className="markdown mt-1 max-h-48 overflow-y-auto rounded-lg bg-sable/60 p-2 text-xs">
                  <Markdown remarkPlugins={[remarkGfm]}>{e.sortie}</Markdown>
                </div>
              )}
            </li>
          ))}
          <li className="text-gris">
            Demande reçue par le pod API <code className="font-mono">{job.pod_api}</code>
          </li>
        </ol>
      )}
    </div>
  );
}
