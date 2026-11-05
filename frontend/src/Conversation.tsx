import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api, estActif, type ChoixAgent, type Job } from "./api";
import { IconeAgent, boutonSecondaire, couleurPod, duree, useJoueurs, useNoms } from "./ui";

const NOMS_FOURNISSEURS: Record<string, string> = { claude: "Claude", deepseek: "DeepSeek", gemini: "Gemini", openai: "GPT" };

const CHOIX: ChoixAgent[] = ["auto", "contenu", "seo", "ads", "veille", "social", "reporting"];

export default function Conversation({
  conversationId,
  agentInitial = "auto",
  verrouille = false,
  onCreee,
}: {
  conversationId: string | null;
  agentInitial?: ChoixAgent;
  // Discussion directe avec un joueur : pas de choix d'agent.
  verrouille?: boolean;
  onCreee: (id: string) => void;
}) {
  const client = useQueryClient();
  const [agent, setAgent] = useState<ChoixAgent>(agentInitial);
  const joueurs = useJoueurs();
  const { noms } = useNoms();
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
      verrouille={verrouille}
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
      <div className={`flex flex-1 flex-col items-center overflow-y-auto px-4 pb-10 ${verrouille ? "pt-8" : "pt-[14vh]"}`}>
        <div className="w-full max-w-2xl">
          <h1
            className={`text-center font-semibold tracking-tighter ${verrouille ? "text-2xl" : "text-3xl sm:text-4xl"}`}
          >
            {verrouille ? `Une mission pour ${joueurs[agent].nom} ?` : "Que doit faire l'agence aujourd'hui ?"}
          </h1>
          <p className="mt-3 text-center text-doux">
            {agent === "auto"
              ? `${joueurs.auto.nom} confie votre demande au bon joueur : ${(["contenu", "seo", "ads", "veille", "social", "reporting"] as const).map((c) => joueurs[c].nom).join(", ")}.`
              : `${joueurs[agent].nom} est sur le coup : ${joueurs[agent].devise}`}
          </p>
          <div className="mt-8">{saisie}</div>
          <div className="mt-5 flex flex-wrap justify-center gap-2">
            {exemples
              .flatMap((a) => a.exemples.slice(0, agent === "auto" ? 1 : 2).map((ex) => ({ a, ex })))
              .map(({ a, ex }) => (
                <button
                  key={ex}
                  onClick={() => envoyer.mutate(ex)}
                  disabled={envoyer.isPending}
                  title={noms[a.cle]}
                  className="max-w-full truncate rounded-full border border-bordure px-3 py-1.5 text-[13px] text-doux transition-colors hover:border-bordure-forte hover:text-texte"
                >
                  {ex}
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
        <div className="mx-auto max-w-3xl space-y-10 px-4 py-8">
          {jobs.data?.map((job) => <Echange key={job.id} job={job} />)}
          {jobs.isLoading && <p className="text-sm text-doux">Chargement…</p>}
          <div ref={fin} />
        </div>
      </div>
      <div className="mx-auto w-full max-w-3xl px-4 pb-4">{saisie}</div>
    </div>
  );
}

function Saisie({
  verrouille,
  agent,
  setAgent,
  occupe,
  onEnvoyer,
  erreur,
}: {
  verrouille: boolean;
  agent: ChoixAgent;
  setAgent: (a: ChoixAgent) => void;
  occupe: boolean;
  onEnvoyer: (texte: string) => void;
  erreur?: string;
}) {
  const [texte, setTexte] = useState("");
  const { noms, courts } = useNoms();
  const valide = texte.trim().length >= 3 && !occupe;
  const envoyer = () => {
    if (!valide) return;
    onEnvoyer(texte.trim());
    setTexte("");
  };
  return (
    <div>
      <div className="rounded-xl border border-bordure bg-fond-doux transition-colors focus-within:border-bordure-forte">
        <textarea
          rows={3}
          value={texte}
          onChange={(e) => setTexte(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              envoyer();
            }
          }}
          placeholder="Demandez un article, un audit SEO, une campagne… ou collez vos chiffres."
          className="block max-h-60 w-full resize-none bg-transparent px-4 pt-3.5 text-[15px] outline-none placeholder:text-doux"
        />
        <div className="flex items-center gap-2 px-3 pb-3">
          <label className={verrouille ? "hidden" : "relative"}>
            <span className="sr-only">Agent</span>
            <select
              value={agent}
              onChange={(e) => setAgent(e.target.value as ChoixAgent)}
              className="h-8 appearance-none rounded-md border border-bordure bg-fond pr-7 pl-2.5 text-[13px] outline-none hover:bg-fond-survol"
            >
              {CHOIX.map((cle) => (
                <option key={cle} value={cle}>
                  {cle === "auto" ? `Auto · ${courts.auto} choisit` : noms[cle]}
                </option>
              ))}
            </select>
            <span className="pointer-events-none absolute top-1/2 right-2.5 -translate-y-1/2 text-[10px] text-doux">▼</span>
          </label>
          <span className={`text-xs text-doux ${verrouille ? "" : "hidden sm:inline"}`}>
            {agent === "auto" ? "Le coach choisit le joueur" : `Confié à : ${courts[agent]}`}
          </span>
          <button
            onClick={envoyer}
            disabled={!valide}
            aria-label="Envoyer"
            className="ml-auto flex h-8 w-8 items-center justify-center rounded-md bg-texte text-inverse transition-opacity hover:opacity-85 disabled:opacity-25"
          >
            <svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden>
              <path d="M8 13V3M3.5 7.5 8 3l4.5 4.5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
        </div>
      </div>
      {erreur && <p className="mt-2 text-sm text-erreur">{erreur}</p>}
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
  const { noms } = useNoms();
  const nomAgent = noms[job.agent];

  return (
    <div className="space-y-5">
      <div className="flex justify-end">
        <p className="max-w-[85%] rounded-xl border border-bordure bg-fond-doux px-4 py-2.5 text-[15px] whitespace-pre-wrap">
          {job.demande}
        </p>
      </div>

      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-2">
          <IconeAgent agent={job.agent} />
          <span className="text-sm font-medium">{nomAgent}</span>
          {job.tentatives > 1 && (
            <span className="rounded-full border border-bordure px-2 py-0.5 text-xs text-doux">
              reprise ×{job.tentatives - 1}
            </span>
          )}
          {job.approuve && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-bordure px-2 py-0.5 text-xs">
              <span className="h-1.5 w-1.5 rounded-full bg-succes" /> Approuvé
            </span>
          )}
        </div>

        <Etapes job={job} />

        {job.resultat && (
          <>
            <div className="markdown">
              <Markdown remarkPlugins={[remarkGfm]}>{job.resultat}</Markdown>
            </div>
            <div className="flex gap-2">
              <button
                onClick={() => {
                  navigator.clipboard.writeText(job.resultat ?? "");
                  setCopie(true);
                  setTimeout(() => setCopie(false), 1500);
                }}
                className={`${boutonSecondaire} h-8 px-3 text-[13px]`}
              >
                {copie ? "Copié" : "Copier"}
              </button>
              {!job.approuve && (
                <button
                  onClick={() => approuver.mutate()}
                  disabled={approuver.isPending}
                  className={`${boutonSecondaire} h-8 px-3 text-[13px]`}
                >
                  Approuver le livrable
                </button>
              )}
              {job.agent === "ads" && <BoutonGoogleAds job={job} />}
            </div>
          </>
        )}
        {job.erreur && (
          <p className="rounded-lg border border-erreur/30 bg-erreur/5 px-3 py-2 text-sm text-erreur">{job.erreur}</p>
        )}
      </div>
    </div>
  );
}

/** Transforme un plan approuvé de l'agent Publicité en campagne Google Ads, créée en pause. */
function BoutonGoogleAds({ job }: { job: Job }) {
  const client = useQueryClient();
  const campagnes = useQuery({ queryKey: ["campagnes-ads"], queryFn: api.campagnesAds });
  const creer = useMutation({
    mutationFn: () => api.creerCampagneAds(job.id),
    onSuccess: () => client.invalidateQueries({ queryKey: ["campagnes-ads"] }),
  });
  const existante = campagnes.data?.find((c) => c.job_id === job.id);
  if (existante) {
    return (
      <span className="inline-flex h-8 items-center gap-1.5 text-[13px] text-doux">
        <span className="h-1.5 w-1.5 rounded-full bg-attente" /> Campagne créée en pause dans Google Ads (onglet
        Connexions)
      </span>
    );
  }
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <button
        onClick={() => creer.mutate()}
        disabled={!job.approuve || creer.isPending}
        title={job.approuve ? "Crée la campagne en pause : vous l'activez dans Google Ads" : "Approuvez d'abord le livrable"}
        className={`${boutonSecondaire} h-8 px-3 text-[13px]`}
      >
        {creer.isPending ? "Création…" : "Créer dans Google Ads (en pause)"}
      </button>
      {creer.error && <span className="text-[13px] text-erreur">{creer.error.message}</span>}
    </span>
  );
}

/** Les étapes du graphe, présentées comme un journal de build. */
function Etapes({ job }: { job: Job }) {
  const [ouvert, setOuvert] = useState<string | null>(null);
  const etapes = ["superviseur", job.agent === "auto" ? "agent" : job.agent, "relecture"];
  const { noms } = useNoms();
  const libelle = (nom: string) =>
    nom === "superviseur" ? noms.auto : nom === "relecture" ? noms.relecture : noms[job.agent];

  return (
    <ol className="divide-y divide-bordure overflow-hidden rounded-lg border border-bordure text-[13px]">
      {etapes.map((nom, i) => {
        const etape = job.etapes[i];
        const enCours = !etape && estActif(job.statut) && job.etapes.length === i;
        const detail = etape && nom !== "relecture";
        return (
          <li key={nom}>
            <button
              disabled={!detail}
              onClick={() => setOuvert(ouvert === nom ? null : nom)}
              className="flex w-full items-center gap-3 px-3 py-2 text-left enabled:hover:bg-fond-doux"
            >
              <span
                className={`h-2 w-2 shrink-0 rounded-full ${
                  etape ? "bg-succes" : enCours ? "animate-pulse bg-attente" : "bg-bordure-forte"
                }`}
              />
              <span className={etape || enCours ? "" : "text-doux"}>{libelle(nom)}</span>
              {enCours && <span className="text-doux">en cours…</span>}
              {etape?.modele && (
                <span
                  title={etape.modele === "claude" ? "Joué par le titulaire" : "Joué par un remplaçant"}
                  className={`rounded-full border px-1.5 py-px text-[11px] ${
                    etape.modele === "claude" ? "border-bordure text-doux" : "border-attente/50 text-attente"
                  }`}
                >
                  {etape.modele === "claude" ? "Claude" : `⇄ ${NOMS_FOURNISSEURS[etape.modele] ?? etape.modele}`}
                </span>
              )}
              {etape && (
                <span className="ml-auto flex items-center gap-3 font-mono text-xs text-doux">
                  <span className="hidden items-center gap-1.5 sm:flex">
                    <span className={`h-1.5 w-1.5 rounded-full ${couleurPod(etape.pod)}`} />
                    {etape.pod}
                  </span>
                  <span>{duree(etape.debut, etape.fin)}</span>
                  {detail && <span>{ouvert === nom ? "−" : "+"}</span>}
                </span>
              )}
            </button>
            {ouvert === nom && etape && (
              <div className="markdown max-h-64 overflow-y-auto border-t border-bordure bg-fond-doux px-4 py-3 text-[13px]">
                <Markdown remarkPlugins={[remarkGfm]}>{etape.sortie}</Markdown>
              </div>
            )}
          </li>
        );
      })}
    </ol>
  );
}
