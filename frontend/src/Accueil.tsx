/** L'accueil : décrire un besoin, suivre ses missions et découvrir l'équipe, dans l'habillage du client.
 *
 * Toucher un expert ouvre sa fiche : une nouvelle mission à lui confier à gauche, le suivi de ce qu'il a fait
 * à droite (en plein écran sur mobile). Les réglages techniques restent repliés dans « Avancé ».
 */
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, estActif, type ChoixAgent, type CleRole, type Job } from "./api";
import { Benchmarks, ChoixApi, Stats, estBanc, useFournisseur, useNotes, useNotesTaches } from "./Avance";
import Conversation from "./Conversation";
import { Sigle } from "./Connexions";
import { allerAuxConnecteurs, useConnecteurs } from "./connecteurs";
import { PropositionsExpert } from "./Propositions";
import { BoutonPlus, Vignettes, useImagesJointes } from "./PiecesJointes";
import { niveau, type Notes } from "./notes";
import {
  AGENTS,
  IconeAgent,
  METIERS,
  ROLE_THEME,
  boutonPrincipal,
  boutonSecondaire,
  ilYA,
  useJoueurs,
  useTheme,
  type Role,
} from "./ui";

const focus = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";

// Clé de rôle des missions suggérées -> agent interne.
const AGENT_DU_ROLE: Partial<Record<CleRole, ChoixAgent>> = Object.fromEntries(
  (Object.entries(ROLE_THEME) as [Role, CleRole][]).filter(([r]) => !estBanc(r) && r !== "relecture").map(([r, c]) => [c, r]),
);

// Missions de départ par expert, quand la détection n'en a pas proposé pour lui.
const MISSIONS_DE_BASE: Record<Exclude<ChoixAgent, "auto">, { label: string; brief: string }[]> = {
  contenu: [
    { label: "Écrire ma lettre d'information", brief: "Rédige la lettre d'information du mois pour mes clients, avec nos nouveautés." },
    { label: "Rédiger un article pour mon site", brief: "Écris un article utile pour mes clients sur une question qu'ils me posent souvent." },
  ],
  seo: [
    { label: "Être mieux trouvé sur Google", brief: "Analyse mon site et dis-moi quoi corriger en priorité pour apparaître plus haut sur Google." },
    { label: "Vérifier ma fiche Google", brief: "Dis-moi comment améliorer ma fiche Google (horaires, photos, avis) pour attirer plus de monde." },
  ],
  ads: [
    { label: "Attirer de nouveaux clients", brief: "Prépare une petite campagne de publicité en ligne pour me faire connaître près de chez moi." },
    { label: "Mettre en avant une offre", brief: "Prépare une publicité pour une offre spéciale, avec un budget raisonnable." },
  ],
  veille: [
    { label: "Savoir ce que font mes concurrents", brief: "Regarde ce que proposent mes principaux concurrents et ce que je pourrais faire mieux." },
    { label: "Repérer les tendances de mon secteur", brief: "Dis-moi ce qui change en ce moment dans mon secteur et comment en profiter." },
  ],
  social: [
    { label: "Publier régulièrement sur les réseaux", brief: "Prépare deux semaines de publications pour Facebook et Instagram, avec des idées de photos." },
    { label: "Annoncer une nouveauté", brief: "Écris les publications pour annoncer une nouveauté à mes clients sur les réseaux sociaux." },
  ],
  reporting: [
    { label: "Comprendre mes chiffres", brief: "Explique-moi simplement mes chiffres de visites et de ventes, et ce que je devrais changer." },
    { label: "Préparer mon bilan du mois", brief: "Prépare un bilan simple de mon mois : ce qui a marché, ce qui a moins marché, quoi faire ensuite." },
  ],
};

export default function Accueil({
  onProfil,
  ouvrir,
}: {
  onProfil: () => void;
  ouvrir?: { role: Role; fois: number; proposition?: string } | null;
}) {
  const [selection, setSelection] = useState<Role | null>(ouvrir?.role ?? null);
  // Une mission choisie dans « Récents » ouvre la fiche de l'expert concerné.
  useEffect(() => {
    if (ouvrir) setSelection(ouvrir.role);
  }, [ouvrir]);
  return (
    <div className="flex min-h-0 min-w-0 flex-1">
      <main className="order-2 min-w-0 flex-1 overflow-y-auto bg-fond">
        <div className="mx-auto w-full max-w-3xl space-y-12 px-4 pt-[6vh] pb-12">
          <div className="space-y-8">
            <EnTeteClient onProfil={onProfil} />
            <NouvelleDemande onConfiee={setSelection} />
          </div>
          <MissionsRecentes onOuvrir={setSelection} />
          <Equipe selection={selection} onChoisir={setSelection} />
        </div>
      </main>
      {selection && (
        <FicheAgent
          key={selection}
          role={selection}
          proposition={ouvrir?.role === selection ? ouvrir.proposition : undefined}
          onFermer={() => {
            // Le focus revient sur la carte qui a ouvert la fiche.
            const carte = document.querySelector<HTMLElement>(`[data-role="${selection}"]`);
            setSelection(null);
            requestAnimationFrame(() => carte?.focus());
          }}
        />
      )}
    </div>
  );
}

function EnTeteClient({ onProfil }: { onProfil: () => void }) {
  const { profil, theme } = useTheme();
  return (
    <div>
      <h1 className="text-4xl leading-tight font-medium tracking-tight sm:text-5xl">
        <span className="texte-degrade">{profil.nom ? `Bonjour, ${profil.nom}` : "Bonjour"}</span>
        <span className="block text-[#c4c7c5]">Que confiez-vous à l'équipe aujourd'hui ?</span>
      </h1>
      <p className="mt-4 text-sm text-doux">
        {profil.detected_sector || profil.secteur
          ? `${theme.vocabulary.team} pour votre activité : ${profil.detected_sector || profil.secteur}.`
          : "Votre équipe marketing est prête."}{" "}
        <button onClick={onProfil} className={`text-accent hover:underline ${focus}`}>
          Présentation « {theme.label} » · changer
        </button>
      </p>
    </div>
  );
}

function NouvelleDemande({ onConfiee }: { onConfiee: (r: Role) => void }) {
  const client = useQueryClient();
  const { profil } = useTheme();
  const joueurs = useJoueurs();
  const [texte, setTexte] = useState("");
  const [agent, setAgent] = useState<ChoixAgent>("auto");
  const [erreur, setErreur] = useState("");
  const images = useImagesJointes();
  const confier = useMutation({
    mutationFn: () => api.creer(texte.trim(), agent, null, images.ids),
    onSuccess: (job) => {
      setTexte("");
      images.vider();
      setAgent("auto");
      client.invalidateQueries({ queryKey: ["jobs"] });
      client.invalidateQueries({ queryKey: ["activite"] });
      onConfiee(job.agent === "auto" ? "auto" : job.agent);
    },
  });
  const envoyer = () => {
    if (texte.trim().length < 3) return setErreur("Décrivez votre besoin en quelques mots.");
    if (images.enCours) return setErreur("Patientez, vos images finissent d'arriver.");
    setErreur("");
    confier.mutate();
  };

  return (
    <section aria-label="Nouvelle mission" className="space-y-4">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          envoyer();
        }}
        className="rounded-[28px] bg-fond-doux px-5 pt-4 pb-3 transition-shadow focus-within:bg-fond focus-within:shadow-[0_2px_12px_rgba(60,64,67,0.18)]"
      >
        <div className="mb-3 empty:hidden"><Vignettes images={images} /></div>
        <textarea
          id="besoin"
          rows={2}
          value={texte}
          onChange={(e) => {
            setTexte(e.target.value);
            if (erreur) setErreur("");
          }}
          onKeyDown={(e) => {
            // Entrée envoie, Maj + Entrée passe à la ligne.
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              envoyer();
            }
          }}
          aria-label="Votre besoin"
          placeholder="Décrivez votre besoin, par exemple : faire venir plus de clients le midi en semaine"
          className="block max-h-60 min-h-14 w-full resize-none bg-transparent text-base outline-none placeholder:text-doux"
        />
        <div className="mt-2 flex items-center gap-1">
          <BoutonPlus images={images} />
          <label className="min-w-0">
            <span className="sr-only">Qui s'en occupe ?</span>
            <select
              value={agent}
              onChange={(e) => setAgent(e.target.value as ChoixAgent)}
              className="h-9 max-w-full min-w-0 truncate rounded-full border-0 bg-transparent px-3 text-sm text-doux outline-none hover:bg-fond-survol focus-visible:ring-2 focus-visible:ring-accent"
            >
              <option value="auto">{joueurs.auto.nom} choisit le bon expert</option>
              {AGENTS.map((a) => (
                <option key={a} value={a}>
                  {joueurs[a].nom} · {METIERS[a].court}
                </option>
              ))}
            </select>
          </label>
          <button
            type="submit"
            disabled={confier.isPending}
            aria-label={confier.isPending ? "Envoi en cours" : "Confier la mission"}
            title="Confier la mission (Entrée)"
            className={`ml-auto flex h-10 w-10 shrink-0 items-center justify-center rounded-full transition-colors ${
              texte.trim() ? "bg-accent text-white hover:bg-accent-fort" : "text-doux hover:bg-fond-survol"
            } ${focus}`}
          >
            <svg aria-hidden viewBox="0 0 24 24" className={`h-5 w-5 ${confier.isPending ? "animate-pulse" : ""}`} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M12 19V5M5.5 11.5 12 5l6.5 6.5" />
            </svg>
          </button>
        </div>
      </form>
      {erreur && <p className="px-5 text-sm text-erreur">{erreur}</p>}
      {confier.error && (
        <p className="px-5 text-sm text-erreur">La mission n'a pas pu être envoyée. Réessayez dans un instant.</p>
      )}

      <p className="sr-only">Missions suggérées pour votre activité</p>
      <div className="flex flex-wrap gap-2">
        {profil.missions_suggerees.map((m) => (
          <button
            key={m.label}
            onClick={() => {
              setTexte(m.brief);
              setAgent(AGENT_DU_ROLE[m.role_key] ?? "auto");
              setErreur("");
            }}
            title={m.brief}
            className={`rounded-full bg-fond-doux px-4 py-2 text-[13px] text-texte transition-colors hover:bg-fond-survol ${focus}`}
          >
            {m.label}
          </button>
        ))}
      </div>
    </section>
  );
}

const useJobsRecents = () =>
  useQuery({
    queryKey: ["jobs"],
    queryFn: api.jobs,
    select: (jobs: Job[]) => jobs.filter((j) => j.origine === "chat"),
    refetchInterval: (r) => (r.state.data?.some((j) => estActif(j.statut)) ? 2000 : 15000),
  });

function MissionsRecentes({ onOuvrir }: { onOuvrir: (r: Role) => void }) {
  const jobs = useJobsRecents();
  const { theme } = useTheme();
  const joueurs = useJoueurs();
  const liste = jobs.data?.slice(0, 3) ?? [];
  if (!liste.length) return null;
  return (
    <section aria-labelledby="titre-missions">
      <h2 id="titre-missions" className="mb-2 text-sm font-medium">
        Vos dernières {theme.vocabulary.missions.toLowerCase()}
      </h2>
      <ul className="divide-y divide-bordure overflow-hidden rounded-xl border border-bordure bg-fond">
        {liste.map((job) => (
          <li key={job.id}>
            <button
              onClick={() => onOuvrir(job.agent === "auto" ? "auto" : job.agent)}
              className={`w-full space-y-2 px-4 py-3 text-left hover:bg-fond-survol ${focus}`}
            >
              <span className="flex items-center gap-2 text-sm">
                <IconeAgent agent={job.agent} petite />
                <span className="min-w-0 truncate font-medium">{job.demande}</span>
                <span className="ml-auto shrink-0 text-xs text-doux">{ilYA(job.cree_le)}</span>
              </span>
              <span className="block text-xs text-doux">
                {joueurs[job.agent].nom} · {METIERS[job.agent].court}
              </span>
              <Parcours job={job} compact />
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Les quatre étapes d'une mission, en mots simples (le vocabulaire suit le thème). */
function Parcours({ job, compact }: { job: Job; compact?: boolean }) {
  const { theme } = useTheme();
  const v = theme.vocabulary;
  const etapes = [v.step_received, v.step_working, v.step_review, v.step_ready];
  // Étapes du graphe : coordination, expert, relecture. « Reçue » est faite dès la création.
  const faites = job.statut === "termine" ? 4 : 1 + Math.max(0, job.etapes.length - 1);
  if (job.statut === "echec") {
    return (
      <span className="block text-xs text-erreur">
        Ce livrable n'a pas pu être préparé. Vous pouvez relancer la mission.
      </span>
    );
  }
  return (
    <ol aria-label="Avancement de la mission" className={`flex gap-1 ${compact ? "text-[11px]" : "text-xs"}`}>
      {etapes.map((e, i) => {
        const faite = i < faites;
        const enCours = !faite && i === faites && estActif(job.statut);
        return (
          <li
            key={e}
            aria-current={enCours ? "step" : undefined}
            className={`flex flex-1 items-center justify-center rounded px-1 py-1 text-center leading-tight ${
              faite ? "bg-succes/15 text-texte" : enCours ? "bg-attente/20 text-texte" : "bg-fond-survol text-doux"
            }`}
          >
            {faite ? "✓ " : ""}
            {e}
          </li>
        );
      })}
    </ol>
  );
}

function Equipe({ selection, onChoisir }: { selection: Role | null; onChoisir: (r: Role) => void }) {
  const { theme } = useTheme();
  const jobs = useJobsRecents();
  const actifs = new Set(jobs.data?.filter((j) => estActif(j.statut)).map((j) => j.agent));
  return (
    <section aria-labelledby="titre-equipe" className="space-y-3">
      <div>
        <h2 id="titre-equipe" className="text-lg font-semibold tracking-tight">
          {theme.vocabulary.team}
        </h2>
        <p className="text-sm text-doux">Touchez un expert pour voir ce qu'il a fait et lui confier une mission.</p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {AGENTS.map((a) => (
          <CarteAgent key={a} role={a} actif={selection === a} auTravail={actifs.has(a)} onChoisir={onChoisir} />
        ))}
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        {(["auto", "relecture", "banc_deepseek"] as Role[]).map((r) => (
          <CarteAgent key={r} role={r} actif={selection === r} petite onChoisir={onChoisir} />
        ))}
      </div>
    </section>
  );
}

function CarteAgent({
  role,
  actif,
  petite,
  auTravail,
  onChoisir,
}: {
  role: Role;
  actif: boolean;
  petite?: boolean;
  auTravail?: boolean;
  onChoisir: (r: Role) => void;
}) {
  const j = useJoueurs()[role];
  return (
    <button
      data-role={role}
      onClick={() => onChoisir(role)}
      aria-pressed={actif}
      aria-label={`${j.metier}. ${j.devise}. ${j.nom}, ${j.titre}.${auTravail ? " Au travail en ce moment." : ""}`}
      className={`flex h-full flex-col gap-3 rounded-xl border bg-fond p-4 text-left transition-colors hover:border-bordure-forte ${focus} ${
        actif ? "border-accent" : "border-bordure"
      }`}
    >
      <span className="space-y-1">
        <span className="flex items-center gap-2">
          <span className="text-sm font-medium">{j.metier}</span>
          {auTravail && (
            <span className="ml-auto inline-flex shrink-0 items-center gap-1 text-xs text-doux">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-attente" /> Au travail
            </span>
          )}
        </span>
        {!petite && <span className="block text-[13px] text-doux">{j.devise}</span>}
      </span>
      <span className="mt-auto flex items-center gap-2.5">
        <IconeAgent agent={role} taille={petite ? "normale" : "moyenne"} />
        <span className="min-w-0">
          <span className="block truncate text-sm">{j.nom}</span>
          <span className="block truncate text-xs text-doux">{j.titre}</span>
        </span>
      </span>
    </button>
  );
}

// --- Fiche d'un expert : un seul panneau pour lui confier une mission et échanger avec lui -----------

function FicheAgent({ role, onFermer, proposition }: { role: Role; onFermer: () => void; proposition?: string }) {
  const j = useJoueurs()[role];
  const fiche = useRef<HTMLDivElement>(null);
  useEffect(() => {
    fiche.current?.focus();
  }, []);
  useEffect(() => {
    const touche = (e: KeyboardEvent) => e.key === "Escape" && onFermer();
    window.addEventListener("keydown", touche);
    return () => window.removeEventListener("keydown", touche);
  }, [onFermer]);

  return (
    <div
      ref={fiche}
      tabIndex={-1}
      role="dialog"
      aria-label={`Fiche de ${j.nom}, ${j.metier}`}
      className="fixed inset-0 z-30 flex flex-col overflow-y-auto bg-fond md:contents"
    >
      <div className="sticky top-0 z-10 flex items-center gap-2 border-b border-bordure bg-fond px-4 py-2 md:hidden">
        <span className="truncate text-sm font-medium">{j.nom}</span>
        <button onClick={onFermer} className={`${boutonSecondaire} ml-auto h-8 text-[13px]`}>
          Fermer
        </button>
      </div>
      <aside
        aria-label={`Échanges avec ${j.nom}`}
        className="order-3 flex flex-col bg-fond md:min-h-0 md:w-[480px] md:shrink-0 md:border-l md:border-bordure"
      >
        <Suivi role={role} onFermer={onFermer} proposition={proposition} />
      </aside>
    </div>
  );
}

/** Les outils de l'expert : ✓ s'il est branché, + pour le connecter (à la manière d'un catalogue). */
function ConnecteursExpert({ role }: { role: Role }) {
  const { charge, liste } = useConnecteurs();
  const siens = liste.filter((c) => c.agents.includes(role as never) && c.etat !== "bientot" && c.etat !== "indisponible");
  if (!charge || siens.length === 0) return null;
  return (
    <div className="flex flex-wrap items-center gap-1.5 border-b border-bordure px-4 py-2.5">
      <span className="mr-1 text-xs text-doux">Outils</span>
      {siens.map((c) => {
        const pret = c.etat === "connecte";
        return (
          <button
            key={c.cle}
            onClick={allerAuxConnecteurs}
            title={pret ? `${c.nom} : connecté` : c.etat === "a_choisir" ? `${c.nom} : ${c.detail}` : `Connecter ${c.nom}`}
            className={`inline-flex items-center gap-1.5 rounded-full border py-0.5 pr-2 pl-0.5 text-xs transition-colors ${focus} ${
              pret ? "border-bordure" : "border-dashed border-bordure-forte text-doux hover:text-texte"
            }`}
          >
            <Sigle c={c} taille="h-5 w-5 rounded-full text-[9px]" />
            {pret ? c.nom : c.etat === "a_choisir" ? `${c.nom} · à régler` : `Connecter ${c.nom}`}
            <span aria-hidden className={pret ? "text-succes" : ""}>
              {pret ? "✓" : "+"}
            </span>
          </button>
        );
      })}
    </div>
  );
}

function NouvelleMission({
  role,
  onConfiee,
}: {
  role: Role;
  onConfiee: (c: { id: string; agent: ChoixAgent }) => void;
}) {
  const client = useQueryClient();
  const { profil, theme } = useTheme();
  const j = useJoueurs()[role];
  const [texte, setTexte] = useState("");
  const [confiee, setConfiee] = useState(false);
  const images = useImagesJointes();
  const agent: ChoixAgent | null = estBanc(role) || role === "relecture" ? null : role;
  const confier = useMutation({
    mutationFn: () => api.creer(texte.trim(), agent!, null, images.ids),
    onSuccess: (job) => {
      setTexte("");
      images.vider();
      setConfiee(true);
      client.invalidateQueries({ queryKey: ["activite"] });
      client.invalidateQueries({ queryKey: ["jobs"] });
      // La discussion s'ouvre aussitôt : on suit la mission et on la poursuit au même endroit.
      onConfiee({ id: job.conversation_id, agent: agent! });
    },
  });

  if (!agent) {
    return (
      <div className="space-y-2 p-4">
        <h2 className="text-sm font-medium">Rien à confier</h2>
        <p className="text-[13px] text-doux">
          {role === "relecture"
            ? `${j.nom} relit automatiquement chaque livrable avant qu'il vous soit rendu.`
            : `${j.nom} prend le relais tout seul si un expert est indisponible.`}{" "}
          Confiez vos missions aux autres membres de l'équipe.
        </p>
      </div>
    );
  }

  // Missions détectées pour ce rôle (toutes pour le coordinateur), puis missions de départ.
  const detectees = profil.missions_suggerees.filter((m) => agent === "auto" || AGENT_DU_ROLE[m.role_key] === agent);
  const suggestions = [...detectees, ...(agent === "auto" ? [] : MISSIONS_DE_BASE[agent])].filter(
    (m, i, liste) => liste.findIndex((x) => x.label === m.label) === i,
  );

  return (
    <div className="space-y-4 p-4">
      <div>
        <h2 className="text-sm font-medium">
          {theme.vocabulary.mission} pour {j.nom}
        </h2>
        <p className="text-[13px] text-doux">Choisissez une suggestion ou décrivez votre besoin.</p>
      </div>
      <ul className="space-y-2">
        {suggestions.slice(0, 5).map((m) => (
          <li key={m.label}>
            <button
              onClick={() => {
                setTexte(m.brief);
                setConfiee(false);
              }}
              className={`w-full rounded-lg border border-bordure p-3 text-left hover:border-bordure-forte ${focus}`}
            >
              <span className="block text-sm font-medium">{m.label}</span>
              <span className="mt-0.5 block text-[13px] text-doux">{m.brief}</span>
            </button>
          </li>
        ))}
      </ul>
      <div className="space-y-2">
        <textarea
          rows={4}
          value={texte}
          onChange={(e) => {
            setTexte(e.target.value);
            setConfiee(false);
          }}
          aria-label={`Mission pour ${j.nom}`}
          placeholder="Décrivez la mission en une ou deux phrases"
          className="block w-full resize-none rounded-lg border border-bordure bg-fond-doux px-3 py-2 text-sm outline-none focus:border-bordure-forte"
        />
        <Vignettes images={images} />
        <div className="flex items-center gap-2">
          <BoutonPlus images={images} className="h-10 w-10 border border-bordure" />
          <button
            onClick={() => texte.trim().length >= 3 && confier.mutate()}
            disabled={confier.isPending || images.enCours}
            className={`${boutonPrincipal} min-w-0 flex-1`}
          >
            {confier.isPending ? "Envoi…" : `Confier à ${j.nom}`}
          </button>
        </div>
        {texte.trim().length > 0 && texte.trim().length < 3 && (
          <p className="text-[13px] text-erreur">Décrivez la mission en quelques mots.</p>
        )}
        {confiee && <p className="text-[13px] text-succes">Mission confiée : suivez son avancement dans le suivi.</p>}
        {confier.error && <p className="text-[13px] text-erreur">La mission n'a pas pu être envoyée. Réessayez.</p>}
      </div>
    </div>
  );
}

function Suivi({ role, onFermer, proposition }: { role: Role; onFermer: () => void; proposition?: string }) {
  const { theme } = useTheme();
  const j = useJoueurs()[role];
  const notes = useNotes(role);
  const fournisseur = useFournisseur(role);
  const [conversation, setConversation] = useState<{ id: string; agent: ChoixAgent } | null>(null);
  const niveauTexte = theme.tiers[{ or: "gold", argent: "silver", bronze: "bronze" }[niveau(notes.note)] as "gold"];

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center gap-3 border-b border-bordure px-4 py-3">
        <IconeAgent agent={role} taille="moyenne" />
        <div className="min-w-0 flex-1">
          <p className="truncate text-xs text-doux">{j.metier}</p>
          <p className="truncate font-medium">
            {j.nom} <span className="font-normal text-doux">· {j.titre}</span>
          </p>
        </div>
        <span className="shrink-0 rounded-full border border-bordure px-2 py-0.5 text-xs" title="Niveau de l'expert">
          {niveauTexte}
        </span>
        <button
          onClick={onFermer}
          aria-label="Fermer la fiche"
          className={`hidden h-8 w-8 items-center justify-center rounded-md text-doux hover:bg-fond-survol hover:text-texte md:flex ${focus}`}
        >
          ×
        </button>
      </div>

      <ConnecteursExpert role={role} />

      {conversation ? (
        <div className="flex min-h-[60vh] flex-1 flex-col md:min-h-0">
          <button
            onClick={() => setConversation(null)}
            className={`border-b border-bordure px-4 py-2 text-left text-sm text-doux hover:text-texte ${focus}`}
          >
            ← Nouvelle mission et suivi
          </button>
          <Conversation
            key={conversation.id}
            conversationId={conversation.id}
            agentInitial={conversation.agent}
            verrouille
            onCreee={() => {}}
          />
        </div>
      ) : (
        <div className="flex-1 md:overflow-y-auto">
          <PropositionsExpert role={role} ouverte={proposition} />
          <div className="border-b border-bordure">
            <NouvelleMission role={role} onConfiee={setConversation} />
          </div>
          <div className="space-y-6 p-4">
            <Jauges role={role} notes={notes} />
            <Activite role={role} onOuvrir={setConversation} />
          </div>
        </div>
      )}
    </div>
  );
}

function StatsTaches({ role }: { role: Role }) {
  return <Stats role={role} notes={useNotesTaches(role)} />;
}

const AIDES = {
  Qualité: "La justesse et le soin des livrables.",
  Rapidité: "Le temps qu'il faut pour vous rendre un livrable.",
  "Recherche web": "Peut aller chercher des informations récentes sur Internet.",
} as const;

/** Quatre jauges compréhensibles, à la place des attributs techniques. */
function Jauges({ role, notes }: { role: Role; notes: Notes }) {
  const agents = useQuery({ queryKey: ["agents"], queryFn: api.agents });
  const fournisseur = useFournisseur(role);
  const mesure = (...cles: string[]) => {
    const a = notes.attributs.find((x) => cles.includes(x.cle));
    // Une note par défaut (aucune donnée) ne s'affiche pas comme une vraie mesure.
    return a && !/^(aucun|non mesuré)/i.test(a.detail) ? a.valeur : null;
  };
  const outils = agents.data?.find((a) => a.cle === role)?.outils ?? [];
  const web = outils.length > 0 && fournisseur === "claude";
  const jauges: { libelle: keyof typeof AIDES; valeur: number | null; texte?: string }[] = [
    { libelle: "Qualité", valeur: mesure("INT", "QUA") },
    { libelle: "Rapidité", valeur: mesure("VIT") },
    ...(AGENTS.includes(role as never) ? [{ libelle: "Recherche web" as const, valeur: web ? 100 : 0, texte: web ? "Oui" : "Non" }] : []),
  ];
  return (
    <section aria-label="Points forts" className="grid grid-cols-2 gap-x-4 gap-y-3">
      {jauges.map((g) => (
        <div key={g.libelle} title={AIDES[g.libelle]}>
          <div className="flex justify-between text-xs">
            <span>{g.libelle}</span>
            <span className="text-doux">{g.texte ?? (g.valeur === null ? "Pas encore mesuré" : `${g.valeur}/100`)}</span>
          </div>
          <div
            role="meter"
            aria-label={`${g.libelle} : ${AIDES[g.libelle]}`}
            aria-valuenow={g.valeur ?? 0}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuetext={g.texte ?? (g.valeur === null ? "pas encore mesuré" : `${g.valeur} sur 100`)}
            className="mt-1 h-1.5 overflow-hidden rounded-full bg-fond-survol"
          >
            <div className="h-full rounded-full bg-succes" style={{ width: `${g.valeur ?? 0}%` }} />
          </div>
        </div>
      ))}
    </section>
  );
}

/** Ce que l'expert a fait : ses missions, de la plus récente à la plus ancienne. */
function Activite({ role, onOuvrir }: { role: Role; onOuvrir: (c: { id: string; agent: ChoixAgent }) => void }) {
  const j = useJoueurs()[role];
  const activite = useQuery({
    queryKey: ["activite", role],
    queryFn: () => api.activite(role),
    enabled: !estBanc(role),
    refetchInterval: (r) => (r.state.data?.some((x) => estActif(x.statut)) ? 2000 : 15000),
  });

  if (estBanc(role)) {
    return (
      <p className="text-[13px] text-doux">
        Le renfort n'a pas de missions à lui : il termine celles d'un expert indisponible, sans que vous ayez rien à faire.
      </p>
    );
  }
  return (
    <section aria-labelledby={`suivi-${role}`}>
      <h3 id={`suivi-${role}`} className="mb-2 text-sm font-medium">
        Ce que {j.nom} a fait
      </h3>
      {activite.isLoading && <p className="text-[13px] text-doux">Chargement…</p>}
      {activite.error && <p className="text-[13px] text-erreur">Le suivi n'a pas pu être chargé. Réessayez dans un instant.</p>}
      {activite.data?.length === 0 && (
        <p className="text-[13px] text-doux">
          {j.nom} n'a pas encore travaillé pour vous. Confiez-lui une première mission
          <span className="md:hidden"> ci-dessus</span>
          <span className="hidden md:inline"> avec le panneau de gauche</span>.
        </p>
      )}
      <ol className="space-y-2">
        {activite.data?.map((job) => (
          <li key={job.id}>
            <button
              onClick={() => onOuvrir({ id: job.conversation_id, agent: job.agent })}
              className={`w-full space-y-2 rounded-lg border border-bordure p-3 text-left hover:border-bordure-forte ${focus}`}
            >
              <span className="flex items-start gap-2 text-sm">
                <span className="line-clamp-2 min-w-0 flex-1">{job.demande}</span>
                <span className="shrink-0 text-xs text-doux">{ilYA(job.cree_le)}</span>
              </span>
              <Parcours job={job} compact />
              {job.statut === "termine" && (
                <span className="block text-xs text-doux">
                  {job.approuve ? "Approuvé · " : ""}Voir le livrable →
                </span>
              )}
            </button>
          </li>
        ))}
      </ol>
    </section>
  );
}
