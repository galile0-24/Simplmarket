/** Propositions de la semaine : les experts proposent d'eux-mêmes des actions, le client approuve, modifie
 * ou refuse. Une dépense ne peut jamais dépasser le solde publicitaire (vérifié aussi par le serveur).
 */
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, urlMedia, type ModificationPublication, type Proposition } from "./api";
import { ApercuPublication, Edition } from "./Apercu";
import { IconeAgent, boutonPrincipal, boutonSecondaire, useJoueurs } from "./ui";

// Mêmes valeurs que le serveur (propositions.py) : budget quotidien minimum et coût pour mille personnes.
const MIN_JOUR: Record<string, number> = { meta: 1, google: 1, linkedin: 10 };
const CPM: Record<string, [number, number]> = { meta: [5, 10], google: [3, 8], linkedin: [25, 45] };
const DUREES: [number, string][] = [
  [1, "1 jour"],
  [2, "2 jours"],
  [7, "1 semaine"],
  [30, "1 mois"],
];
const TYPES: Record<Proposition["type"], string> = {
  publication: "Publication",
  campagne_sponsorisee: "Sponsorisé",
  article: "Article",
  reglage: "Réglage",
};

const euros = (n: number) => n.toLocaleString("fr-FR", { style: "currency", currency: "EUR", maximumFractionDigits: 2 });
const nombre = (n: number) => n.toLocaleString("fr-FR");
export const enAttente = (p: Proposition) => p.statut === "proposee" || p.statut === "modifiee";

/** Campagne sponsorisée : la page de paiement de la régie s'ouvre dès l'approbation (onglet ouvert pendant le
 * clic, pour ne pas être bloqué par le navigateur, puis dirigé vers la bonne adresse). */
async function approuverEtPayer(p: Proposition, avant?: () => Promise<unknown>) {
  const onglet = p.type === "campagne_sponsorisee" ? window.open("about:blank", "_blank") : null;
  try {
    if (avant) await avant();
    const r = await api.approuverProposition(p.id);
    const paiement = r.liens?.[r.liens.length - 1]?.url;
    if (onglet) {
      if (paiement) onglet.location.href = paiement;
      else onglet.close();
    }
    return r;
  } catch (e) {
    onglet?.close();
    throw e;
  }
}

export function usePropositions() {
  return useQuery({
    queryKey: ["propositions"],
    queryFn: api.propositions,
    // Pendant la préparation (liste vide), on revient voir de temps en temps.
    refetchInterval: (q) => (q.state.data?.length ? false : 20_000),
  });
}

function useBudgetPub() {
  return useQuery({ queryKey: ["budget-pub"], queryFn: api.budgetPub });
}

/** Ouvre la fiche de l'expert, avec la proposition dépliée. */
export function ouvrirProposition(p: Proposition) {
  window.dispatchEvent(new CustomEvent("simplmarket:proposition", { detail: { role: p.expert, id: p.id } }));
}

/* ------------------------------------------------------------------ */
/* Bulle, au-dessus de « Nouvelle mission »                             */
/* ------------------------------------------------------------------ */

export function BullePropositions({ large, onOuvrir }: { large: boolean; onOuvrir: () => void }) {
  const { data } = usePropositions();
  if (!data?.length) return null;
  const attente = data.filter(enAttente);
  if (!large) {
    return (
      <button
        onClick={onOuvrir}
        title={attente.length ? `${attente.length} proposition(s) de vos experts` : "Tout est traité"}
        className="relative mb-2 flex h-11 w-11 items-center justify-center rounded-full bg-accent text-sm font-semibold text-white"
      >
        {attente.length || "✓"}
      </button>
    );
  }
  return (
    <button
      onClick={onOuvrir}
      aria-label={attente.length ? `Propositions de la semaine : ${attente.map((p) => p.titre).join(", ")}` : "Propositions de la semaine : tout est traité"}
      className="mb-2 w-full rounded-2xl bg-accent px-4 py-3 text-left text-white shadow-[0_8px_20px_-12px_var(--accent-ombre)] transition-transform hover:-translate-y-px"
    >
      {attente.length === 0 ? (
        <span className="text-sm font-medium">Tout est traité ✓</span>
      ) : (
        <>
          <span className="block text-xs font-medium opacity-90">Cette semaine, vos experts proposent :</span>
          <ul className="mt-1.5 space-y-1">
            {attente.slice(0, 3).map((p) => (
              <li key={p.id} className="truncate text-[13px] font-medium">
                · {p.titre}
              </li>
            ))}
          </ul>
          {attente.length > 3 && <span className="mt-1 block text-xs opacity-90">+{attente.length - 3}</span>}
        </>
      )}
    </button>
  );
}

/* ------------------------------------------------------------------ */
/* Panneau latéral                                                      */
/* ------------------------------------------------------------------ */

export function TiroirPropositions({ onFermer }: { onFermer: () => void }) {
  const { data, isLoading } = usePropositions();
  const panneau = useRef<HTMLDivElement>(null);
  useEffect(() => {
    panneau.current?.focus();
    const touche = (e: KeyboardEvent) => e.key === "Escape" && onFermer();
    window.addEventListener("keydown", touche);
    return () => window.removeEventListener("keydown", touche);
  }, [onFermer]);
  const liste = [...(data ?? [])].sort((a, b) => Number(!enAttente(a)) - Number(!enAttente(b)) || a.priorite - b.priorite);

  return (
    <div className="fixed inset-0 z-40 flex justify-end">
      <button aria-label="Fermer les propositions" onClick={onFermer} className="absolute inset-0 bg-black/30" />
      <div
        ref={panneau}
        tabIndex={-1}
        role="dialog"
        aria-label="Propositions de la semaine"
        className="fenetre-entree relative flex h-full w-full flex-col bg-fond shadow-2xl outline-none sm:w-[460px]"
      >
        <div className="flex items-center gap-3 border-b border-bordure px-5 py-4">
          <div className="min-w-0 flex-1">
            <h2 className="font-semibold tracking-tight">Propositions de la semaine</h2>
            <p className="text-[13px] text-doux">Vos experts proposent, vous décidez. Rien ne part sans votre accord.</p>
          </div>
          <button onClick={onFermer} className={`${boutonSecondaire} h-8 text-[13px]`}>
            Fermer
          </button>
        </div>
        <div className="flex-1 space-y-3 overflow-y-auto p-4">
          {isLoading && <p className="text-sm text-doux">Chargement…</p>}
          {!isLoading && liste.length === 0 && (
            <p className="text-sm text-doux">Vos experts préparent leurs propositions. Revenez dans quelques minutes.</p>
          )}
          {liste.map((p) => (
            <CarteProposition key={p.id} p={p} onOuvrirExpert={() => (ouvrirProposition(p), onFermer())} />
          ))}
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Carte d'une proposition (panneau et fiche de l'expert)               */
/* ------------------------------------------------------------------ */

export function CarteProposition({
  p,
  onOuvrirExpert,
  ouverte = false,
}: {
  p: Proposition;
  onOuvrirExpert?: () => void;
  ouverte?: boolean;
}) {
  const client = useQueryClient();
  const j = useJoueurs()[p.expert];
  const budget = useBudgetPub();
  const [edition, setEdition] = useState(false);
  const carte = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (ouverte) carte.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [ouverte]);
  const maj = () => {
    client.invalidateQueries({ queryKey: ["propositions"] });
    client.invalidateQueries({ queryKey: ["budget-pub"] });
    client.invalidateQueries({ queryKey: ["jobs"] });
    client.invalidateQueries({ queryKey: ["activite"] });
  };
  const approuver = useMutation({
    mutationFn: () => approuverEtPayer(p),
    onSuccess: maj,
  });
  const refuser = useMutation({ mutationFn: () => api.refuserProposition(p.id), onSuccess: maj });
  const disponible = budget.data?.disponible ?? 0;
  const depasse = !!p.budget_propose && p.budget_propose > disponible + 1e-9;
  const attente = enAttente(p);

  return (
    <div
      ref={carte}
      className={`space-y-3 rounded-xl border bg-fond p-4 ${ouverte ? "border-accent ring-2 ring-accent/15" : "border-bordure"}`}
    >
      <div
        role={onOuvrirExpert ? "button" : undefined}
        tabIndex={onOuvrirExpert ? 0 : undefined}
        onClick={onOuvrirExpert}
        onKeyDown={(e) => onOuvrirExpert && (e.key === "Enter" || e.key === " ") && (e.preventDefault(), onOuvrirExpert())}
        className={`flex items-start gap-3 ${onOuvrirExpert ? "cursor-pointer" : ""}`}
        title={onOuvrirExpert ? `Ouvrir la fiche de ${j.nom}` : undefined}
      >
        <IconeAgent agent={p.expert} petite />
        <div className="min-w-0 flex-1">
          <p className="truncate text-xs text-doux">
            {j.nom} · {TYPES[p.type]}
          </p>
          <p className="font-medium leading-snug">{p.titre}</p>
          {p.description && <p className="mt-1 text-[13px] text-doux">{p.description}</p>}
          {!!p.budget_propose && (
            <p className="mt-1.5 text-[13px]">
              {euros(p.budget_propose)} sur {p.duree_proposee ?? 1} jour{(p.duree_proposee ?? 1) > 1 ? "s" : ""}
              {p.portee && (
                <span className="text-doux">
                  {" "}
                  · {nombre(p.portee[0])} à {nombre(p.portee[1])} personnes
                </span>
              )}
            </p>
          )}
        </div>
        <Badge p={p} />
      </div>

      {!edition && <ContenuProposition p={p} deplie={!onOuvrirExpert || ouverte} onModifier={attente ? () => setEdition(true) : undefined} />}

      {p.resultat && !attente && <p className="rounded-lg bg-fond-doux px-3 py-2 text-[13px]">{p.resultat}</p>}
      {!attente && !!p.liens?.length && (
        <div className="flex flex-wrap gap-2">
          {p.liens.map((l, i) => (
            <a
              key={l.url}
              href={l.url}
              target="_blank"
              rel="noreferrer"
              className={`${i === p.liens!.length - 1 ? boutonPrincipal : boutonSecondaire} h-8 text-[13px]`}
            >
              {l.libelle} ↗
            </a>
          ))}
        </div>
      )}

      {attente && edition && (
        <Modification p={p} disponible={disponible} onFin={() => setEdition(false)} />
      )}

      {attente && !edition && (
        <>
          {depasse && (
            <p className="text-[13px] text-erreur">
              Ce budget dépasse votre solde publicitaire ({euros(disponible)}) : modifiez le montant pour approuver.
            </p>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={() => approuver.mutate()}
              disabled={approuver.isPending || refuser.isPending || depasse || (!!p.budget_propose && budget.isLoading)}
              className={`${boutonPrincipal} h-8 text-[13px]`}
            >
              {approuver.isPending ? "Approbation…" : "Approuver"}
            </button>
            <button
              onClick={() => setEdition(true)}
              aria-label="Modifier la proposition"
              className={`${boutonSecondaire} h-8 gap-1.5 text-[13px]`}
            >
              <Crayon /> Modifier
            </button>
            <button
              onClick={() => refuser.mutate()}
              disabled={approuver.isPending || refuser.isPending}
              className="h-8 rounded-full px-3 text-[13px] text-doux hover:bg-fond-survol hover:text-texte"
            >
              Refuser
            </button>
          </div>
        </>
      )}
      {(approuver.error || refuser.error) && (
        <p className="text-[13px] text-erreur">{(approuver.error ?? refuser.error)?.message}</p>
      )}
    </div>
  );
}

/** Le post, l'article ou le réglage proposé, tel qu'il sera publié, avec sa photo. */
function ContenuProposition({ p, deplie, onModifier }: { p: Proposition; deplie: boolean; onModifier?: () => void }) {
  const [ouvert, setOuvert] = useState(deplie);
  const client = useQueryClient();
  const avecPhoto = p.contenu.type === "social";
  const photo = useMutation({
    mutationFn: async (fichier: File | null) =>
      api.modifierProposition(p.id, { media_id: fichier ? (await api.envoyerMedia(fichier)).id : null }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["propositions"] }),
  });
  if (!ouvert) {
    return (
      <button onClick={() => setOuvert(true)} className="text-[13px] text-accent hover:underline">
        Voir le contenu proposé{avecPhoto && !p.media_id ? " (photo à fournir)" : ""} ▾
      </button>
    );
  }
  return (
    <div className="space-y-3">
      <div className="relative">
        {onModifier && (
          <button
            onClick={onModifier}
            aria-label="Modifier le contenu"
            title="Modifier"
            className="absolute top-0 right-0 z-10 flex h-8 w-8 items-center justify-center rounded-full text-doux hover:bg-fond-survol hover:text-texte"
          >
            <Crayon />
          </button>
        )}
        <ApercuPublication p={p.contenu} image={p.media_id ? urlMedia(p.media_id) : undefined} />
      </div>
      {avecPhoto && enAttente(p) && (
        <div className="flex flex-wrap items-center gap-2 text-[13px]">
          <label className={`${boutonSecondaire} h-8 cursor-pointer text-[13px]`}>
            {photo.isPending ? "Envoi…" : p.media_id ? "Changer la photo" : "+ Ajouter une photo"}
            <input
              type="file"
              accept="image/jpeg,image/png,image/webp"
              className="sr-only"
              disabled={photo.isPending}
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) photo.mutate(f);
                e.target.value = "";
              }}
            />
          </label>
          {p.media_id && (
            <button onClick={() => photo.mutate(null)} disabled={photo.isPending} className="text-doux hover:text-texte">
              Retirer la photo
            </button>
          )}
          <span className="text-doux">
            {p.type === "campagne_sponsorisee"
              ? "Elle sera utilisée dans la publicité. Vidéo : bientôt, avec la médiathèque."
              : "Photo JPEG, PNG ou WebP. Vidéo : bientôt, avec la médiathèque."}
          </span>
        </div>
      )}
      {photo.error && <p className="text-[13px] text-erreur">{photo.error.message}</p>}
    </div>
  );
}

function Badge({ p }: { p: Proposition }) {
  const [texte, classe] =
    p.statut === "refusee"
      ? ["Refusée", "border-bordure text-doux"]
      : p.statut === "approuvee" || p.statut === "appliquee"
        ? ["Approuvée", "border-succes/40 bg-succes/10 text-succes"]
        : [`Priorité ${p.priorite}`, p.priorite === 1 ? "border-accent/40 bg-accent-doux text-accent" : "border-bordure text-doux"];
  return <span className={`shrink-0 rounded-full border px-2 py-0.5 text-[11px] font-medium ${classe}`}>{texte}</span>;
}

function Crayon() {
  return (
    <svg aria-hidden viewBox="0 0 24 24" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16v4zM13.5 6.5l4 4" />
    </svg>
  );
}

/* ------------------------------------------------------------------ */
/* Modification : contenu (même éditeur que les publications) et budget */
/* ------------------------------------------------------------------ */

function Modification({ p, disponible, onFin }: { p: Proposition; disponible: number; onFin: () => void }) {
  const client = useQueryClient();
  const maj = () => {
    client.invalidateQueries({ queryKey: ["propositions"] });
    client.invalidateQueries({ queryKey: ["budget-pub"] });
  };
  const contenu = useMutation({
    mutationFn: (champs: ModificationPublication) => api.modifierProposition(p.id, { contenu: champs }),
    onSuccess: maj,
  });
  return (
    <div className="space-y-3">
      {!!p.budget_propose && <EditeurBudget p={p} disponible={disponible} onFin={onFin} />}
      <Edition p={p.contenu} onFin={onFin} enregistrerVia={(champs) => contenu.mutateAsync(champs)} />
    </div>
  );
}

function EditeurBudget({ p, disponible, onFin }: { p: Proposition; disponible: number; onFin: () => void }) {
  const client = useQueryClient();
  const [montant, setMontant] = useState(String(p.budget_propose ?? ""));
  const [duree, setDuree] = useState(p.duree_proposee ?? 7);
  const [libre, setLibre] = useState(!DUREES.some(([d]) => d === (p.duree_proposee ?? 7)));
  const valeur = Number(montant.replace(",", "."));
  const regie = p.regie ?? "meta";
  const parJour = duree > 0 ? valeur / duree : 0;
  const [bas, haut] = CPM[regie] ?? CPM.meta;
  const depasse = valeur > disponible + 1e-9;
  const tropBas = valeur > 0 && parJour < (MIN_JOUR[regie] ?? 1);
  const invalide = !(valeur > 0) || !(duree >= 1) || depasse || tropBas;
  const maj = () => {
    client.invalidateQueries({ queryKey: ["propositions"] });
    client.invalidateQueries({ queryKey: ["budget-pub"] });
    client.invalidateQueries({ queryKey: ["jobs"] });
  };
  const enregistrer = useMutation({
    mutationFn: (puisApprouver: boolean) => {
      const enregistrer = () => api.modifierProposition(p.id, { budget_propose: valeur, duree_proposee: duree });
      return puisApprouver ? approuverEtPayer(p, enregistrer) : enregistrer();
    },
    onSuccess: () => {
      maj();
      onFin();
    },
  });

  return (
    <fieldset className="space-y-3 rounded-xl border border-accent/40 p-4">
      <legend className="px-1 text-sm font-medium">Budget</legend>
      <p className="text-[13px] text-doux">
        Solde publicitaire disponible : <strong className="text-texte">{euros(disponible)}</strong>
      </p>
      <label className="block space-y-1 text-[13px]">
        <span className="text-doux">Montant total (€)</span>
        <input
          inputMode="decimal"
          value={montant}
          onChange={(e) => setMontant(e.target.value)}
          aria-invalid={depasse || tropBas}
          className="h-9 w-40 rounded-xl border border-bordure bg-fond px-3 text-sm tabular-nums outline-none focus:border-accent"
        />
      </label>
      <div className="space-y-1.5 text-[13px]">
        <span className="text-doux">Durée</span>
        <div className="flex flex-wrap gap-1.5">
          {DUREES.map(([d, libelle]) => (
            <button
              key={d}
              type="button"
              aria-pressed={!libre && duree === d}
              onClick={() => {
                setDuree(d);
                setLibre(false);
              }}
              className={`h-8 rounded-full border px-3 ${!libre && duree === d ? "border-accent bg-accent-doux text-accent" : "border-bordure text-doux"}`}
            >
              {libelle}
            </button>
          ))}
          <label className={`flex h-8 items-center gap-1.5 rounded-full border px-3 ${libre ? "border-accent text-accent" : "border-bordure text-doux"}`}>
            <input
              type="number"
              min={1}
              max={365}
              aria-label="Nombre de jours"
              value={libre ? duree : ""}
              placeholder="…"
              onFocus={() => setLibre(true)}
              onChange={(e) => {
                setLibre(true);
                setDuree(Math.max(0, Math.round(Number(e.target.value))));
              }}
              className="w-12 bg-transparent text-right tabular-nums outline-none"
            />
            jours
          </label>
        </div>
      </div>
      <div aria-live="polite" className="grid grid-cols-2 gap-2 rounded-lg bg-fond-doux p-3 text-[13px]">
        <div>
          <p className="text-doux">Budget par jour</p>
          <p className="text-base font-semibold tabular-nums">{valeur > 0 && duree >= 1 ? euros(parJour) : "—"}</p>
        </div>
        <div>
          <p className="text-doux">Portée estimée</p>
          <p className="text-base font-semibold tabular-nums">
            {valeur > 0 ? `${nombre(Math.round((valeur / haut) * 1000))} à ${nombre(Math.round((valeur / bas) * 1000))}` : "—"}
          </p>
        </div>
      </div>
      {depasse && (
        <p className="text-[13px] text-erreur">Ce montant dépasse votre solde disponible ({euros(disponible)}).</p>
      )}
      {tropBas && !depasse && (
        <p className="text-[13px] text-erreur">
          Sous le minimum de la plateforme ({euros(MIN_JOUR[regie] ?? 1)} par jour) : augmentez le montant ou raccourcissez la durée.
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => enregistrer.mutate(true)}
          disabled={invalide || enregistrer.isPending}
          className={`${boutonPrincipal} h-8 text-[13px]`}
        >
          Approuver avec ce budget
        </button>
        <button
          type="button"
          onClick={() => enregistrer.mutate(false)}
          disabled={invalide || enregistrer.isPending}
          className={`${boutonSecondaire} h-8 text-[13px]`}
        >
          Enregistrer
        </button>
      </div>
      {enregistrer.error && <p className="text-[13px] text-erreur">{enregistrer.error.message}</p>}
    </fieldset>
  );
}

/* ------------------------------------------------------------------ */
/* Fiche de l'expert : ses propositions de la semaine                   */
/* ------------------------------------------------------------------ */

export function PropositionsExpert({ role, ouverte }: { role: string; ouverte?: string | null }) {
  const { data } = usePropositions();
  const siennes = (data ?? []).filter((p) => p.expert === role && (enAttente(p) || p.id === ouverte));
  if (!siennes.length) return null;
  return (
    <section aria-label="Propositions de la semaine" className="space-y-2 border-b border-bordure p-4">
      <h2 className="text-sm font-medium">Ses propositions de la semaine</h2>
      {siennes.map((p) => (
        <CarteProposition key={p.id} p={p} ouverte={p.id === ouverte} />
      ))}
    </section>
  );
}
