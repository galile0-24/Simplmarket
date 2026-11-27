/** Budget mensuel : une seule enveloppe, répartie entre l'IA (le travail des experts) et la publicité.
 *
 * Phase de test : rien n'est facturé. Le budget sert à voir ce que coûte Simplmarket et à plafonner les
 * dépenses ; la publicité est payée directement par le compte publicitaire du client.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Budget, type MouvementEntree, type Portefeuille as DonneesPortefeuille } from "./api";
import { boutonPrincipal, boutonSecondaire } from "./ui";

const date = (iso: string) => new Date(iso).toLocaleDateString("fr-FR", { day: "numeric", month: "long" });
const euros = (n: number) => n.toLocaleString("fr-FR", { style: "currency", currency: "EUR" });

export function useAbonnement() {
  return useQuery({ queryKey: ["budget"], queryFn: api.budget, refetchInterval: 60_000 });
}

const ETATS: Record<Budget["mode"], { texte: (d: Budget) => string; couleur: string }> = {
  normal: {
    texte: (d) => `Le budget repart à zéro le ${date(d.renouvellement)}.`,
    couleur: "bg-accent",
  },
  allege: {
    texte: (d) =>
      `Plus de 80 % du budget IA est utilisé : l'équipe continue avec un modèle plus léger jusqu'au ${date(d.renouvellement)}.`,
    couleur: "bg-attente",
  },
  pause: {
    texte: (d) =>
      `Budget IA atteint : les nouvelles missions reprendront le ${date(d.renouvellement)}, ou dès que vous augmentez la part IA.`,
    couleur: "bg-erreur",
  },
};

function Barre({ libelle, pourcentage, couleur }: { libelle: string; pourcentage: number; couleur: string }) {
  const part = Math.min(pourcentage, 100);
  return (
    <div
      role="meter"
      aria-label={libelle}
      aria-valuenow={part}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuetext={`${pourcentage} % utilisés`}
      className="h-2.5 overflow-hidden rounded-full bg-fond-survol"
    >
      <div className={`h-full rounded-full ${couleur}`} style={{ width: `${part}%` }} />
    </div>
  );
}

/** Les deux jauges du mois (IA et publicité) : réutilisées dans le tableau de bord. */
export function JaugeAbonnement({ d }: { d: Budget }) {
  const etat = ETATS[d.mode];
  return (
    <div className="space-y-5 rounded-2xl border border-bordure bg-fond p-5">
      <div className="flex items-baseline justify-between gap-3">
        <p className="text-sm">
          Budget du mois : <b>{euros(d.total)}</b>
        </p>
      </div>
      <div className="space-y-2">
        <div className="flex items-baseline justify-between gap-3 text-sm">
          <span>
            IA (le travail des experts){d.ia_par_defaut && <span className="text-doux"> · budget de sécurité</span>}
          </span>
          <span className="tabular-nums">
            <b className="text-lg">{d.ia.pourcentage} %</b>{" "}
            <span className="text-doux">
              {euros(d.ia.utilise)} sur {euros(d.ia.budget)}
            </span>
          </span>
        </div>
        <Barre libelle="Part IA du budget utilisée ce mois-ci" pourcentage={d.ia.pourcentage} couleur={etat.couleur} />
      </div>
      <div className="space-y-2">
        <div className="flex items-baseline justify-between gap-3 text-sm">
          <span>Publicité</span>
          <span className="tabular-nums">
            <b className="text-lg">{d.pub.pourcentage} %</b>{" "}
            <span className="text-doux">
              {euros(d.pub.utilise)} réservés sur {euros(d.pub.budget)}
            </span>
          </span>
        </div>
        <Barre libelle="Part publicité du budget réservée ce mois-ci" pourcentage={d.pub.pourcentage} couleur="bg-accent" />
      </div>
      <p className="text-[13px] text-doux">{etat.texte(d)}</p>
    </div>
  );
}

export default function Abonnement() {
  const budget = useAbonnement();
  const d = budget.data;
  return (
    <div className="min-w-0 flex-1 overflow-y-auto bg-fond">
      <div className="mx-auto max-w-3xl space-y-8 px-4 py-8 sm:px-6">
        <div>
          <h1 className="text-3xl font-semibold tracking-tighter">Budget</h1>
          <p className="mt-1 text-sm text-doux">
            Un seul budget par mois, que vous répartissez entre le travail des experts (IA) et la publicité. Rien n'est
            facturé pendant la phase de test : ce budget sert à voir ce que coûte Simplmarket et à ne jamais dépasser
            ce que vous avez prévu.
          </p>
        </div>
        {budget.error && <p className="text-sm text-erreur">Le budget n'a pas pu être chargé. Réessayez dans un instant.</p>}
        {!d ? (
          !budget.error && <p className="text-sm text-doux">Chargement…</p>
        ) : (
          <>
            {d.portefeuille_vide && (
              <p role="alert" className="rounded-lg border border-erreur/40 bg-erreur/5 px-3 py-2 text-sm text-erreur">
                Le portefeuille est vide : les experts sont en pause jusqu'au prochain versement.
              </p>
            )}
            <Portefeuille />
            <JaugeAbonnement d={d} />
            <Repartition d={d} />
            <Rapport />
          </>
        )}
      </div>
    </div>
  );
}

/** Le client fixe le montant total, puis la part IA ; la publicité reçoit le reste. */
function Repartition({ d }: { d: Budget }) {
  const client = useQueryClient();
  const [total, setTotal] = useState(String(d.ia_par_defaut && d.pub.budget === 0 ? "" : d.total));
  const [ia, setIa] = useState(String(d.ia_par_defaut ? "" : d.ia.budget));
  const montant = Number(total.replace(",", "."));
  const partIa = Math.min(Number(ia.replace(",", ".")) || 0, montant || 0);
  const pub = Math.max((montant || 0) - partIa, 0);
  const valide = montant > 0 && partIa > 0 && partIa <= montant;
  const regler = useMutation({
    mutationFn: () => api.reglerBudget(Math.round(partIa * 100) / 100, Math.round(pub * 100) / 100),
    onSuccess: (b) => {
      client.setQueryData(["budget"], b);
      client.invalidateQueries({ queryKey: ["budget-pub"] });
      client.invalidateQueries({ queryKey: ["propositions"] });
    },
  });
  const champ =
    "h-10 w-40 rounded-xl border border-bordure bg-fond px-3 text-sm tabular-nums outline-none focus:border-accent";

  return (
    <section aria-labelledby="titre-repartition" className="space-y-4 rounded-2xl border border-bordure p-5">
      <h2 id="titre-repartition" className="text-lg font-semibold tracking-tight">
        Votre budget mensuel
      </h2>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (valide) regler.mutate();
        }}
      >
        <div className="flex flex-wrap gap-6">
          <label className="space-y-1 text-[13px]">
            <span className="block text-doux">Budget total par mois (€)</span>
            <input inputMode="decimal" value={total} onChange={(e) => setTotal(e.target.value)} placeholder="500" className={champ} />
          </label>
          <label className="space-y-1 text-[13px]">
            <span className="block text-doux">Dont IA (€)</span>
            <input inputMode="decimal" value={ia} onChange={(e) => setIa(e.target.value)} placeholder="50" className={champ} />
          </label>
        </div>
        {montant > 0 && (
          <>
            <input
              type="range"
              min={0}
              max={montant}
              step={Math.max(montant / 100, 1)}
              value={partIa}
              onChange={(e) => setIa(e.target.value)}
              aria-label="Répartition entre l'IA et la publicité"
              className="w-full accent-[var(--accent)]"
            />
            <div className="grid grid-cols-2 gap-2 rounded-lg bg-fond-doux p-3 text-[13px]">
              <div>
                <p className="text-doux">IA</p>
                <p className="text-base font-semibold tabular-nums">
                  {euros(partIa)} · {Math.round((partIa / montant) * 100)} %
                </p>
              </div>
              <div>
                <p className="text-doux">Publicité</p>
                <p className="text-base font-semibold tabular-nums">
                  {euros(pub)} · {Math.round((pub / montant) * 100)} %
                </p>
              </div>
            </div>
          </>
        )}
        {montant > 0 && Number(ia.replace(",", ".")) > montant && (
          <p className="text-[13px] text-erreur">La part IA ne peut pas dépasser le budget total.</p>
        )}
        <p className="text-[13px] text-doux">
          La publicité est payée directement par vos comptes publicitaires (Meta, Google) : ce montant est un plafond
          que vos experts ne dépasseront jamais dans leurs propositions.
        </p>
        <button type="submit" disabled={!valide || regler.isPending} className={boutonPrincipal}>
          {regler.isPending ? "Enregistrement…" : "Enregistrer le budget"}
        </button>
        {regler.isSuccess && <span className="ml-3 text-sm text-succes">Budget enregistré.</span>}
        {regler.error && <p className="text-sm text-erreur">{regler.error.message}</p>}
      </form>
    </section>
  );
}

const libellesCategorie = { ia: "IA", pub: "Publicité", autre: "Autre" } as const;
const champPetit = "h-9 rounded-xl border border-bordure bg-fond px-3 text-sm outline-none focus:border-accent";

function usePortefeuille() {
  return useQuery({ queryKey: ["portefeuille"], queryFn: api.portefeuille });
}

/** Argent mis dans Simplmarket (saisi à la main) et ce qui en a été dépensé. */
function Portefeuille() {
  const client = useQueryClient();
  const p = usePortefeuille();
  const [mode, setMode] = useState<"versement" | "depense" | null>(null);
  const maj = (r: DonneesPortefeuille) => {
    client.setQueryData(["portefeuille"], r);
    client.invalidateQueries({ queryKey: ["budget"] });
    client.invalidateQueries({ queryKey: ["budget-pub"] });
    client.invalidateQueries({ queryKey: ["propositions"] });
  };
  const supprimer = useMutation({ mutationFn: api.supprimerMouvement, onSuccess: maj });
  const d = p.data;
  if (!d) return p.error ? <p className="text-sm text-erreur">Le portefeuille n'a pas pu être chargé.</p> : null;

  const chiffres = [
    { libelle: "Versé", valeur: d.verse },
    { libelle: "Dépensé", valeur: d.depense, detail: `IA ${euros(d.ia)} · pub ${euros(d.pub)}${d.autre ? ` · autre ${euros(d.autre)}` : ""}` },
    { libelle: "Solde", valeur: d.solde, fort: true },
  ];
  return (
    <section aria-labelledby="titre-portefeuille" className="space-y-4 rounded-2xl border border-bordure p-5">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="titre-portefeuille" className="mr-auto text-lg font-semibold tracking-tight">
          Portefeuille
        </h2>
        <button onClick={() => setMode(mode === "versement" ? null : "versement")} className={`${boutonPrincipal} h-9 text-[13px]`}>
          Ajouter de l'argent
        </button>
        <button onClick={() => setMode(mode === "depense" ? null : "depense")} className={`${boutonSecondaire} h-9 text-[13px]`}>
          Ajouter une dépense
        </button>
      </div>
      {!d.actif && (
        <p className="text-[13px] text-doux">
          Ajoutez l'argent que vous consacrez à ce client : chaque mission (IA) et chaque campagne publicitaire en sera
          déduite, pour savoir exactement ce que coûte Simplmarket.
        </p>
      )}
      <div className="grid gap-px overflow-hidden rounded-xl border border-bordure bg-bordure sm:grid-cols-3">
        {chiffres.map((c) => (
          <div key={c.libelle} className="bg-fond p-4">
            <p className="text-xs text-doux">{c.libelle}</p>
            <p className={`mt-0.5 text-xl font-semibold tabular-nums ${c.fort && c.valeur < 0 ? "text-erreur" : ""}`}>
              {euros(c.valeur)}
            </p>
            {c.detail && <p className="mt-0.5 text-[12px] text-doux">{c.detail}</p>}
          </div>
        ))}
      </div>
      {mode && <FormulaireMouvement type={mode} onFin={(r) => (maj(r), setMode(null))} />}
      {d.pub_incomplete && (
        <p className="text-[13px] text-doux">
          Une partie de la dépense publicitaire n'a pas pu être relue chez Meta : le montant affiché peut être en
          dessous de la réalité.
        </p>
      )}
      {d.mouvements.length > 0 && (
        <ul className="divide-y divide-bordure rounded-xl border border-bordure text-sm">
          {d.mouvements.map((m) => (
            <li key={m.id} className="flex items-center gap-3 px-4 py-2.5">
              <span className="w-24 shrink-0 text-[13px] text-doux">{new Date(m.jour).toLocaleDateString("fr-FR")}</span>
              <span className="min-w-0 flex-1 truncate">
                {m.type === "versement" ? "Versement" : `Dépense ${libellesCategorie[m.categorie ?? "autre"].toLowerCase()}`}
                {m.libelle && <span className="text-doux"> · {m.libelle}</span>}
              </span>
              <span className={`tabular-nums ${m.type === "versement" ? "text-succes" : ""}`}>
                {m.type === "versement" ? "+" : "−"}
                {euros(m.montant)}
              </span>
              <button
                onClick={() => supprimer.mutate(m.id)}
                aria-label="Supprimer ce mouvement"
                className="h-7 w-7 rounded-full text-doux hover:bg-fond-survol hover:text-texte"
              >
                ×
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function FormulaireMouvement({ type, onFin }: { type: "versement" | "depense"; onFin: (r: DonneesPortefeuille) => void }) {
  const [montant, setMontant] = useState("");
  const [libelle, setLibelle] = useState("");
  const [categorie, setCategorie] = useState<"ia" | "pub" | "autre">("pub");
  const [jour, setJour] = useState(new Date().toISOString().slice(0, 10));
  const valeur = Number(montant.replace(",", "."));
  const ajouter = useMutation({
    mutationFn: () => {
      const m: MouvementEntree = { type, montant: valeur, libelle, jour, ...(type === "depense" ? { categorie } : {}) };
      return api.ajouterMouvement(m);
    },
    onSuccess: onFin,
  });
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (valeur > 0) ajouter.mutate();
      }}
      className="flex flex-wrap items-end gap-3 rounded-xl bg-fond-doux p-4"
    >
      <label className="space-y-1 text-[13px]">
        <span className="block text-doux">Montant (€)</span>
        <input inputMode="decimal" value={montant} onChange={(e) => setMontant(e.target.value)} placeholder="500" className={`${champPetit} w-28 tabular-nums`} autoFocus />
      </label>
      {type === "depense" && (
        <label className="space-y-1 text-[13px]">
          <span className="block text-doux">Pour</span>
          <select value={categorie} onChange={(e) => setCategorie(e.target.value as "ia" | "pub" | "autre")} className={champPetit}>
            <option value="pub">Publicité</option>
            <option value="ia">IA</option>
            <option value="autre">Autre</option>
          </select>
        </label>
      )}
      <label className="space-y-1 text-[13px]">
        <span className="block text-doux">Date</span>
        <input type="date" value={jour} onChange={(e) => setJour(e.target.value)} className={champPetit} />
      </label>
      <label className="min-w-40 flex-1 space-y-1 text-[13px]">
        <span className="block text-doux">Note (facultatif)</span>
        <input
          value={libelle}
          onChange={(e) => setLibelle(e.target.value)}
          placeholder={type === "versement" ? "Budget de décembre" : "Boost Facebook lancé à la main"}
          maxLength={200}
          className={`${champPetit} w-full`}
        />
      </label>
      <button type="submit" disabled={!(valeur > 0) || ajouter.isPending} className={`${boutonPrincipal} h-9 text-[13px]`}>
        {type === "versement" ? "Ajouter au portefeuille" : "Enregistrer la dépense"}
      </button>
      {ajouter.error && <p className="w-full text-[13px] text-erreur">{ajouter.error.message}</p>}
    </form>
  );
}

/** Mois par mois : ce qui a été dépensé et ce que ça a produit, pour mesurer la rentabilité. */
function Rapport() {
  const p = usePortefeuille();
  const lignes = p.data?.mois ?? [];
  const valeur = (n: number | null) => (n === null ? "—" : euros(n));
  return (
    <section aria-labelledby="titre-rapport" className="space-y-3 rounded-2xl border border-bordure p-5">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="titre-rapport" className="mr-auto text-lg font-semibold tracking-tight">
          Rapport de rentabilité
        </h2>
        <a href="/api/portefeuille/rapport.csv" className={`${boutonSecondaire} h-9 text-[13px]`}>
          Exporter (CSV)
        </a>
      </div>
      {lignes.length === 0 ? (
        <p className="text-[13px] text-doux">Le rapport se remplira au fil des missions et des versements.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-left text-[13px]">
            <thead className="text-doux">
              <tr className="border-b border-bordure">
                <th className="py-2 pr-3 font-normal">Mois</th>
                <th className="py-2 pr-3 text-right font-normal">Versé</th>
                <th className="py-2 pr-3 text-right font-normal">IA</th>
                <th className="py-2 pr-3 text-right font-normal">Publicité</th>
                <th className="py-2 pr-3 text-right font-normal">Total dépensé</th>
                <th className="py-2 pr-3 text-right font-normal">Missions</th>
                <th className="py-2 pr-3 text-right font-normal">Publications</th>
                <th className="py-2 pr-3 text-right font-normal">IA / mission</th>
                <th className="py-2 text-right font-normal">Coût / publication</th>
              </tr>
            </thead>
            <tbody className="tabular-nums">
              {lignes.map((l) => (
                <tr key={l.mois} className="border-b border-bordure last:border-0">
                  <td className="py-2 pr-3">
                    {new Date(`${l.mois}-01T12:00:00`).toLocaleDateString("fr-FR", { month: "long", year: "numeric" })}
                  </td>
                  <td className="py-2 pr-3 text-right">{euros(l.verse)}</td>
                  <td className="py-2 pr-3 text-right">{euros(l.ia)}</td>
                  <td className="py-2 pr-3 text-right">{euros(l.pub)}</td>
                  <td className="py-2 pr-3 text-right font-medium">{euros(l.total)}</td>
                  <td className="py-2 pr-3 text-right">{l.missions}</td>
                  <td className="py-2 pr-3 text-right">{l.publications}</td>
                  <td className="py-2 pr-3 text-right">{valeur(l.cout_ia_par_mission)}</td>
                  <td className="py-2 text-right">{valeur(l.cout_par_publication)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="text-[12px] text-doux">
        IA : coût réel des modèles. Publicité : dépense relevée chez Meta pour les campagnes créées par Simplmarket, plus
        les dépenses ajoutées à la main.
      </p>
    </section>
  );
}
