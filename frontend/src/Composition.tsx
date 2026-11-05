import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type CleAgent, type Conversation as ConversationResume, type Fournisseur } from "./api";
import { CarteFut, calculerNotes, cumuler, niveau, type Notes } from "./CarteFut";
import Conversation from "./Conversation";
import Roadmap from "./Roadmap";
import { IconeAgent, boutonSecondaire, ilYA, useJoueurs, type Role, type RoleBanc } from "./ui";

// Place de chaque joueur sur le terrain, en % (attaque en haut).
const PLACES: { role: CleAgent | "relecture"; x: number; y: number }[] = [
  { role: "social", x: 50, y: 12 },
  { role: "ads", x: 18, y: 25 },
  { role: "seo", x: 82, y: 25 },
  { role: "contenu", x: 50, y: 41 },
  { role: "veille", x: 27, y: 62 },
  { role: "reporting", x: 73, y: 62 },
  { role: "relecture", x: 50, y: 86 },
];

const AGENTS: CleAgent[] = ["contenu", "seo", "ads", "veille", "social", "reporting"];

// Pastille de chaque modèle sur le banc (couleur, sigle).
const MODELES: Record<Fournisseur, { couleur: string; sigle: string }> = {
  claude: { couleur: "#d97757", sigle: "C" },
  deepseek: { couleur: "#4d6bfe", sigle: "DS" },
  gemini: { couleur: "#7c6cf2", sigle: "G" },
  openai: { couleur: "#10a37f", sigle: "GPT" },
};

const NOMS_MODELES: Record<Fournisseur, string> = { claude: "Claude", deepseek: "DeepSeek", gemini: "Gemini", openai: "GPT" };

function AvatarModele({ cle, petite }: { cle: Fournisseur; petite?: boolean }) {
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

const useAffectations = () => useQuery({ queryKey: ["affectations"], queryFn: api.affectations });
const useBanc = () => useQuery({ queryKey: ["banc"], queryFn: api.banc, refetchInterval: 10_000 });
const useBenchmarks = () => useQuery({ queryKey: ["benchmarks"], queryFn: api.benchmarks, refetchInterval: 10 * 60_000 });

const REMPLACANTS: Exclude<Fournisseur, "claude">[] = ["deepseek", "gemini", "openai"];
const roleBanc = (f: Exclude<Fournisseur, "claude">) => `banc_${f}` as RoleBanc;
const estBanc = (r: Role): r is RoleBanc => r.startsWith("banc_");

const ARTIFICIAL_ANALYSIS = "https://artificialanalysis.ai";

/** L'API qui joue ce joueur : celle choisie dans sa fiche (Claude par défaut), ou celle de son banc. */
function useFournisseur(role: Role): Fournisseur {
  const affectations = useAffectations().data;
  if (estBanc(role)) return role.slice(5) as Fournisseur;
  return affectations?.[role] ?? "claude";
}

/** Notes de travail : les tâches du poste, ou celles de toute l'équipe pour l'entraîneur et le gardien. */
function useNotesTaches(role: Role): Notes {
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
function useNotes(role: Role): Notes {
  const fournisseur = useFournisseur(role);
  const benchmarks = useBenchmarks().data?.fournisseurs[fournisseur];
  const taches = useNotesTaches(role);
  return benchmarks ? { note: benchmarks.note, attributs: benchmarks.attributs } : taches;
}

/** L'écran principal : l'équipe sur le terrain. Touchez une carte pour parler au joueur et voir ses stats. */
export default function Composition() {
  const [selection, setSelection] = useState<Role | null>(null);
  const coach = useJoueurs().auto;
  const fournisseurCoach = useFournisseur("auto");

  return (
    <div className="flex min-h-0 flex-1">
      <div className="flex min-w-0 flex-1 flex-col items-center gap-5 overflow-y-auto bg-fond-doux px-4 py-6">
        <div className="flex w-full max-w-2xl flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold tracking-tighter sm:text-3xl">Composition</h1>
            <p className="mt-1 text-sm text-doux">Touchez un joueur pour lui parler, changer son API et voir ses stats.</p>
          </div>
          <button
            onClick={() => setSelection("auto")}
            className={`flex items-center gap-2.5 rounded-full border bg-fond py-1.5 pr-4 pl-1.5 text-left text-sm transition-colors hover:border-bordure-forte ${
              selection === "auto" ? "border-texte" : "border-bordure"
            }`}
          >
            <IconeAgent agent="auto" />
            <span className="leading-tight">
              <b className="font-medium">{coach.nom}</b> <span className="text-doux">· entraîneur</span>
              <span className="block text-xs text-doux">{NOMS_MODELES[fournisseurCoach]} · choisit le joueur</span>
            </span>
          </button>
        </div>

        <BandeauSemaine />
        <Terrain selection={selection} onChoisir={setSelection} />
        <Banc selection={selection} onChoisir={setSelection} />
      </div>

      {selection &&
        (estBanc(selection) ? (
          <PanneauRemplacant key={selection} role={selection} onFermer={() => setSelection(null)} />
        ) : (
          <PanneauJoueur key={selection} role={selection} onFermer={() => setSelection(null)} />
        ))}
    </div>
  );
}

function Terrain({ selection, onChoisir }: { selection: Role | null; onChoisir: (r: Role) => void }) {
  const ligne = "absolute border-2 border-white/60";
  return (
    <div
      className="@container relative shrink-0 overflow-hidden rounded-xl shadow-lg"
      style={{
        width: "min(100%, calc((100dvh - 19rem) * 0.7))",
        aspectRatio: "7 / 10",
        background: "repeating-linear-gradient(180deg, #2f8f3a 0 10%, #2a8234 10% 20%)",
      }}
    >
      {/* Tracé du terrain */}
      <div className={`${ligne} inset-[3%] rounded-sm`} />
      <div className="absolute inset-x-[3%] top-1/2 h-0.5 bg-white/60" />
      <div className={`${ligne} top-1/2 left-1/2 h-[22cqw] w-[22cqw] -translate-1/2 rounded-full`} />
      <div className={`${ligne} top-[3%] left-1/2 h-[15%] w-[56%] -translate-x-1/2 border-t-0`} />
      <div className={`${ligne} top-[3%] left-1/2 h-[6%] w-[26%] -translate-x-1/2 border-t-0`} />
      <div className={`${ligne} bottom-[3%] left-1/2 h-[15%] w-[56%] -translate-x-1/2 border-b-0`} />
      <div className={`${ligne} bottom-[3%] left-1/2 h-[6%] w-[26%] -translate-x-1/2 border-b-0`} />

      {PLACES.map((p) => (
        <div key={p.role} className="absolute w-[19cqw] -translate-1/2" style={{ left: `${p.x}%`, top: `${p.y}%` }}>
          <Carte role={p.role} actif={selection === p.role} onChoisir={onChoisir} />
        </div>
      ))}
    </div>
  );
}

function Carte({ role, actif, onChoisir }: { role: Role; actif: boolean; onChoisir: (r: Role) => void }) {
  const fournisseur = useFournisseur(role);
  const notes = useNotes(role);
  return (
    <CarteFut
      role={role}
      notes={notes}
      actif={actif}
      fournisseur={NOMS_MODELES[fournisseur]}
      onClick={() => onChoisir(role)}
      className="w-full"
    />
  );
}

type Onglet = "discuter" | "benchmarks" | "taches";

/** D'où viennent les joueurs : l'équipe de la semaine réelle, ou l'équipe fixe si elle n'est pas configurée. */
function BandeauSemaine() {
  const client = useQueryClient();
  const semaine = useQuery({ queryKey: ["semaine"], queryFn: api.semaine });
  const actualiser = useMutation({
    mutationFn: api.actualiserSemaine,
    onSuccess: () => setTimeout(() => client.invalidateQueries({ queryKey: ["semaine"] }), 1500),
  });
  const s = semaine.data;
  if (!s) return null;

  const fin = s.jusquau ? new Date(s.jusquau) : null;
  const debut = fin ? new Date(fin.getTime() - 6 * 86_400_000) : null;
  const jour = (d: Date) => d.toLocaleDateString("fr-FR", { day: "numeric", month: "short" });

  return (
    <div className="flex w-full max-w-2xl flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-bordure bg-fond px-3 py-2 text-[13px]">
      {!s.configuree ? (
        <span className="text-doux">
          Équipe fixe. Avec une clé Claude (<code className="font-mono text-xs">ANTHROPIC_API_KEY</code>), l'équipe
          de la semaine de l'UEFA est mise à jour chaque lundi.
        </span>
      ) : (
        <>
          <span className="font-medium">Équipe de la semaine</span>
          {fin && debut ? (
            <span className="min-w-0 truncate text-doux">
              {jour(debut)} – {jour(fin)} ·{" "}
              {s.url ? (
                <a href={s.url} target="_blank" rel="noreferrer" className="underline hover:text-texte">
                  {s.source}
                </a>
              ) : (
                s.source
              )}
            </span>
          ) : (
            <span className="text-doux">Pas encore trouvée : équipe fixe en attendant</span>
          )}
          {s.statut === "en_cours" && <span className="text-attente">Recherche en cours…</span>}
          {s.statut === "echec" && (
            <span className="min-w-0 truncate text-erreur" title={s.erreur ?? ""}>
              Dernière recherche en échec : {s.erreur}
            </span>
          )}
          <button
            onClick={() => actualiser.mutate()}
            disabled={actualiser.isPending || s.statut === "en_cours"}
            className={`${boutonSecondaire} ml-auto h-7 px-2.5 text-xs`}
          >
            Actualiser
          </button>
        </>
      )}
    </div>
  );
}

/** Le banc : un remplaçant par API. Ils finissent la tâche automatiquement si l'API d'un joueur tombe en panne. */
function Banc({ selection, onChoisir }: { selection: Role | null; onChoisir: (r: Role) => void }) {
  const benchmarks = useBenchmarks().data;
  const banc = useBanc();
  return (
    <section className="w-full max-w-2xl">
      <p className="mb-3 text-xs text-doux">
        Banc des remplaçants · si l'API d'un joueur tombe en panne, un remplaçant finit la tâche à sa place.
        {benchmarks?.configure ? (
          <>
            {" "}
            Stats : benchmarks{" "}
            <a href={ARTIFICIAL_ANALYSIS} target="_blank" rel="noreferrer" className="underline hover:text-texte">
              Artificial Analysis
            </a>
            .
          </>
        ) : (
          <>
            {" "}
            Ajoutez <code className="font-mono">ARTIFICIAL_ANALYSIS_KEY</code> pour que les stats soient les benchmarks
            des modèles.
          </>
        )}
      </p>
      <div className="mx-auto grid max-w-sm grid-cols-3 gap-3">
        {REMPLACANTS.map((f) => {
          const disponible = banc.data?.find((b) => b.cle === f)?.disponible ?? true;
          return (
            <div key={f} className={disponible ? "" : "opacity-45 grayscale"} title={disponible ? undefined : "Pas de clé d'API"}>
              <Carte role={roleBanc(f)} actif={selection === roleBanc(f)} onChoisir={onChoisir} />
            </div>
          );
        })}
      </div>
    </section>
  );
}

/** Choix de l'API d'un joueur : Claude, DeepSeek, Gemini ou GPT, avec la note de chacune. */
function ChoixApi({ role }: { role: Role }) {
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
                actuel === b.cle ? "border-texte bg-fond-survol" : "border-bordure hover:border-bordure-forte"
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

function EnTete({ role, sousTitre, notes, onFermer }: { role: Role; sousTitre: string; notes: Notes; onFermer: () => void }) {
  const j = useJoueurs()[role];
  return (
    <div className="flex items-center gap-3 border-b border-bordure px-4 py-3">
      <IconeAgent agent={role} />
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium">
          {j.nom} <span className="font-normal text-doux">· {sousTitre}</span>
        </p>
        <p className="truncate text-xs text-doux">{j.devise}</p>
      </div>
      <span className={`rounded-md px-2 py-0.5 text-sm font-bold tabular-nums ${PASTILLES[niveau(notes.note)]}`}>
        {notes.note}
      </span>
      <button
        onClick={onFermer}
        aria-label="Fermer"
        className="flex h-8 w-8 items-center justify-center rounded-md text-doux hover:bg-fond-survol hover:text-texte"
      >
        ×
      </button>
    </div>
  );
}

/** Les benchmarks de l'API d'un joueur, attribut par attribut. */
function Benchmarks({ fournisseur }: { fournisseur: Fournisseur }) {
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

function Attributs({ attributs }: { attributs: Notes["attributs"] }) {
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

const panneau =
  "fixed inset-0 z-30 flex flex-col bg-fond md:static md:z-auto md:w-[480px] md:shrink-0 md:border-l md:border-bordure";

function PanneauJoueur({ role, onFermer }: { role: Role; onFermer: () => void }) {
  const fournisseur = useFournisseur(role);
  const notes = useNotes(role);
  const notesTaches = useNotesTaches(role);
  const joueurs = useJoueurs();
  // Le gardien relit automatiquement chaque livrable : on ne lui confie pas de mission.
  const discute = role !== "relecture";
  const onglets: { cle: Onglet; libelle: string }[] = [
    ...(discute ? [{ cle: "discuter" as const, libelle: "Discuter" }] : []),
    { cle: "benchmarks", libelle: "Benchmarks" },
    { cle: "taches", libelle: role === "auto" || role === "relecture" ? "Tâches" : "Tâches & roadmap" },
  ];
  const [onglet, setOnglet] = useState<Onglet>(onglets[0].cle);

  return (
    <aside className={panneau}>
      <EnTete
        role={role}
        sousTitre={`${NOMS_MODELES[fournisseur]} · ${joueurs[role].poste}`}
        notes={notes}
        onFermer={onFermer}
      />
      <ChoixApi role={role} />

      <nav className="-mb-px flex gap-1 border-b border-bordure px-2">
        {onglets.map((o) => (
          <button
            key={o.cle}
            onClick={() => setOnglet(o.cle)}
            className={`relative px-3 pt-2 pb-2.5 text-sm ${onglet === o.cle ? "text-texte" : "text-doux hover:text-texte"}`}
          >
            {o.libelle}
            {onglet === o.cle && <span className="absolute inset-x-2 bottom-0 h-0.5 rounded-full bg-texte" />}
          </button>
        ))}
      </nav>

      {onglet === "discuter" && discute && <Discussion role={role as CleAgent | "auto"} />}
      {onglet === "benchmarks" && <Benchmarks fournisseur={fournisseur} />}
      {onglet === "taches" && <Stats role={role} notes={notesTaches} />}
    </aside>
  );
}

/** Un remplaçant du banc : son API, ses benchmarks, et quand il entre en jeu. */
function PanneauRemplacant({ role, onFermer }: { role: RoleBanc; onFermer: () => void }) {
  const fournisseur = role.slice(5) as Fournisseur;
  const notes = useNotes(role);
  const infos = useBanc().data?.find((b) => b.cle === fournisseur);
  const joueurs = useJoueurs();

  return (
    <aside className={panneau}>
      <EnTete role={role} sousTitre={`${NOMS_MODELES[fournisseur]} · remplaçant`} notes={notes} onFermer={onFermer} />
      <div className="space-y-3 border-b border-bordure p-4 text-[13px] text-doux">
        <p>
          {joueurs[role].nom} est joué par <b className="text-texte">{infos?.nom ?? fournisseur}</b>
          {infos && <span className="font-mono text-xs"> ({infos.modele})</span>}. Si l'API d'un joueur tombe en panne
          pendant une tâche, il entre automatiquement pour la finir. Pour qu'un joueur utilise {NOMS_MODELES[fournisseur]}{" "}
          tout le temps, choisissez-la dans sa fiche.
        </p>
        {infos && !infos.disponible && (
          <p className="rounded-lg border border-attente/40 bg-attente/5 px-3 py-2 text-texte">
            Pas de clé d'API pour {infos.nom} : il reste sur le banc. Ajoutez-la dans .env pour le faire jouer.
          </p>
        )}
        {infos && infos.stats.taches > 0 && (
          <p>
            A joué {infos.stats.taches} tâche{infos.stats.taches > 1 ? "s" : ""} ({infos.stats.terminees} réussie
            {infos.stats.terminees > 1 ? "s" : ""}).
          </p>
        )}
      </div>
      <Benchmarks fournisseur={fournisseur} />
    </aside>
  );
}

const PASTILLES = {
  or: "bg-[#e6c35c] text-[#3b2a05]",
  argent: "bg-[#cbd5e1] text-[#1e293b]",
  bronze: "bg-[#c98a55] text-[#3b1f0a]",
};

/** La discussion avec un joueur : ses conversations passées, ou une nouvelle. */
function Discussion({ role }: { role: CleAgent | "auto" }) {
  const conversations = useQuery({ queryKey: ["conversations"], queryFn: api.conversations });
  // Le coach voit toutes les discussions ; un joueur, seulement les siennes.
  const liste: ConversationResume[] = (conversations.data ?? []).filter((c) => role === "auto" || c.agent === role);
  // undefined : la plus récente, null : nouvelle discussion.
  const [choix, setChoix] = useState<string | null | undefined>(undefined);
  const courante = choix === undefined ? (liste[0]?.id ?? null) : choix;
  const client = useQueryClient();
  const supprimer = useMutation({
    mutationFn: api.supprimerConversation,
    onSuccess: () => {
      setChoix(null);
      client.invalidateQueries({ queryKey: ["conversations"] });
      client.invalidateQueries({ queryKey: ["stats-agents"] });
    },
  });

  if (conversations.isLoading) return <p className="p-4 text-sm text-doux">Chargement…</p>;

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center gap-2 border-b border-bordure px-3 py-2">
        <select
          value={courante ?? ""}
          onChange={(e) => setChoix(e.target.value || null)}
          className="h-8 min-w-0 flex-1 rounded-md border border-bordure bg-fond px-2 text-[13px] outline-none"
        >
          <option value="">Nouvelle discussion</option>
          {liste.map((c) => (
            <option key={c.id} value={c.id}>
              {c.titre} · {ilYA(c.maj_le)}
            </option>
          ))}
        </select>
        {courante && (
          <button
            onClick={() => supprimer.mutate(courante)}
            disabled={supprimer.isPending}
            title="Supprimer cette discussion"
            className={`${boutonSecondaire} h-8 w-8 px-0 text-doux`}
          >
            ×
          </button>
        )}
        <button onClick={() => setChoix(null)} className={`${boutonSecondaire} h-8 px-3 text-[13px]`}>
          Nouvelle
        </button>
      </div>
      <Conversation
        key={courante ?? "nouvelle"}
        conversationId={courante}
        agentInitial={role}
        verrouille
        onCreee={setChoix}
      />
    </div>
  );
}

function Stats({ role, notes }: { role: Role; notes: Notes }) {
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
                    <div className="h-full rounded-full bg-texte" style={{ width: `${(stats.data[cle].taches / max) * 100}%` }} />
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
