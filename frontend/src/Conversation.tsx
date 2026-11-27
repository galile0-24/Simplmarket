import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api, estActif, type ChoixAgent, type Job } from "./api";
import Apercus from "./Apercu";
import { BoutonsRegies, PanneauEmail, PanneauPublier } from "./Diffusion";
import { BoutonPlus, ImagesMission, Vignettes, useImagesJointes } from "./PiecesJointes";
import { IconeAgent, boutonSecondaire, duree, useJoueurs, useNoms } from "./ui";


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
    mutationFn: ({ demande, images = [] }: { demande: string; images?: string[] }) =>
      api.creer(demande, agent, conversationId, images),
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
      onEnvoyer={(demande, images, reussi) => envoyer.mutate({ demande, images }, { onSuccess: reussi })}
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
                  onClick={() => envoyer.mutate({ demande: ex })}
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
  onEnvoyer: (texte: string, images: string[], reussi: () => void) => void;
  erreur?: string;
}) {
  const [texte, setTexte] = useState("");
  const { noms, courts } = useNoms();
  const images = useImagesJointes();
  const valide = texte.trim().length >= 3 && !occupe && !images.enCours;
  const envoyer = () => {
    if (!valide) return;
    onEnvoyer(texte.trim(), images.ids, () => {
      setTexte("");
      images.vider();
    });
  };
  return (
    <div>
      <div className="rounded-xl border border-bordure bg-fond-doux transition-colors focus-within:border-bordure-forte">
        <div className="px-4 pt-3 pb-1 empty:hidden"><Vignettes images={images} /></div>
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
          <BoutonPlus images={images} className="h-8 w-8" />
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
            className="ml-auto flex h-8 w-8 items-center justify-center rounded-md bg-accent text-white transition-colors hover:bg-accent-fort disabled:opacity-25"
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
  const auto = useQuery({ queryKey: ["publication-auto"], queryFn: api.publicationAuto, enabled: job.agent === "social" });
  const publieSeul = job.agent === "social" && !!auto.data?.actif && auto.data.reseaux.length > 0;
  const approuver = useMutation({
    mutationFn: () => api.approuver(job.id),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["conversation", job.conversation_id] });
      client.invalidateQueries({ queryKey: ["publications"] });
    },
  });
  const { noms } = useNoms();
  const nomAgent = noms[job.agent];
  const medias = useQuery({ queryKey: ["medias", job.id], queryFn: () => api.mediasDuJob(job.id), staleTime: Infinity });

  return (
    <div className="space-y-5">
      <ImagesMission medias={medias.data ?? []} />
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
            <Livrable job={job} />
            <div className="flex flex-wrap gap-2">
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
                  {publieSeul ? "Approuver et publier" : "Approuver le livrable"}
                </button>
              )}
            </div>
            {approuver.data?.publication_auto_message && (
              <p role="status" className="rounded-lg border border-bordure bg-fond-doux px-3 py-2 text-[13px]">
                {approuver.data.publication_auto_message}
              </p>
            )}
            {job.agent === "ads" && <BoutonsRegies job={job} />}
            {job.agent === "social" && <PanneauPublier job={job} />}
            {job.agent === "contenu" && <PanneauEmail job={job} />}
          </>
        )}
        {job.erreur && (
          <p className="rounded-lg border border-erreur/30 bg-erreur/5 px-3 py-2 text-sm text-erreur">{job.erreur}</p>
        )}
      </div>
    </div>
  );
}

// Agents dont les livrables sont des contenus à publier : ils ont un aperçu.
const AGENTS_PUBLIES = ["contenu", "social", "ads"];

/** Le livrable : son aperçu tel qu'il sera publié (par défaut), ou son texte complet. */
function Livrable({ job }: { job: Job }) {
  const publiable = job.statut === "termine" && AGENTS_PUBLIES.includes(job.agent);
  const apercu = useQuery({ queryKey: ["apercu", job.id], queryFn: () => api.apercu(job.id), enabled: publiable });
  const [vue, setVue] = useState<"apercu" | "texte">("apercu");
  const publications = apercu.data?.publications ?? [];
  const avecApercu = publiable && publications.length > 0;

  const texte = (
    <div className="markdown">
      <Markdown remarkPlugins={[remarkGfm]}>{job.resultat ?? ""}</Markdown>
    </div>
  );
  if (!publiable || apercu.isError || (apercu.isSuccess && !avecApercu)) return texte;
  if (apercu.isLoading) return <p className="text-sm text-doux">Préparation de l'aperçu…</p>;

  return (
    <div className="space-y-4">
      <div role="tablist" aria-label="Affichage du livrable" className="inline-flex rounded-lg border border-bordure p-0.5">
        {(
          [
            ["apercu", "Aperçu de la publication"],
            ["texte", "Texte complet"],
          ] as const
        ).map(([cle, libelle]) => (
          <button
            key={cle}
            role="tab"
            aria-selected={vue === cle}
            onClick={() => setVue(cle)}
            className={`rounded-md px-3 py-1 text-[13px] ${vue === cle ? "bg-fond-survol font-medium" : "text-doux hover:text-texte"}`}
          >
            {libelle}
          </button>
        ))}
      </div>
      {vue === "apercu" ? <Apercus publications={publications} jobId={job.id} approuve={job.approuve} /> : texte}
    </div>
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
              {etape && (
                <span className="ml-auto flex items-center gap-3 font-mono text-xs text-doux">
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
