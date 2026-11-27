/** Tableau de bord : les performances des missions et la consommation d'IA (tokens, recherches, coût, budget).
 *
 * Graphiques à une seule série (pas de légende), barres fines, infobulle sur chaque barre et tableau des données
 * pour les lecteurs d'écran. Le détail par modèle (noms des fournisseurs) reste dans « Avancé ».
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type PosteConsommation, type Reseau, type TableauDeBord as Donnees } from "./api";
import Frise from "./Frise";
import { JaugeAbonnement, useAbonnement } from "./Abonnement";
import Historique from "./Historique";
import { METIERS, useJoueurs, type Role } from "./ui";

const PERIODES = [7, 30, 90];

export const SOURCES: Record<string, string> = {
  mission: "Vos missions",
  "test de charge": "Tests de charge",
  "détection du site": "Analyse de votre site",
  aperçu: "Aperçus des publications",
  "Google Ads": "Préparation des campagnes Google Ads",
  "équipe de la semaine": "Équipe de la semaine",
  "meta Ads": "Préparation des campagnes Meta Ads",
  "linkedin Ads": "Préparation des campagnes LinkedIn Ads",
  "boîte de réception": "Réponses proposées aux messages",
};

const nombre = new Intl.NumberFormat("fr-FR");
const compact = new Intl.NumberFormat("fr-FR", { notation: "compact", maximumFractionDigits: 1 });
const dollars = (v: number) =>
  new Intl.NumberFormat("fr-FR", { style: "currency", currency: "USD", maximumFractionDigits: v < 1 ? 3 : 2 }).format(v);
const pourcent = (a: number, b: number) => (b ? `${Math.round((a / b) * 100)} %` : "—");
const jourCourt = (iso: string) => new Date(iso).toLocaleDateString("fr-FR", { day: "numeric", month: "short" });

function dureeLisible(s: number | null) {
  if (s === null) return "—";
  return s < 60 ? `${Math.round(s)} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`;
}

export default function TableauDeBord() {
  const [vue, setVue] = useState<"apercu" | "historique">("apercu");
  const [jours, setJours] = useState(30);
  const tdb = useQuery({
    queryKey: ["tableau-de-bord", jours],
    queryFn: () => api.tableauDeBord(jours),
    refetchInterval: 15000,
    enabled: vue === "apercu",
  });
  const d = tdb.data;

  return (
    <div className="flex-1 overflow-y-auto bg-fond">
      <div className="mx-auto max-w-5xl space-y-8 px-4 py-8">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-3xl font-semibold tracking-tighter">Tableau de bord</h1>
            <p className="mt-1 text-sm text-doux">Ce que l'équipe a fait pour vous, et ce que ça a consommé.</p>
          </div>
          {vue === "apercu" && <div role="group" aria-label="Période" className="inline-flex rounded-lg border border-bordure bg-fond p-0.5">
            {PERIODES.map((p) => (
              <button
                key={p}
                onClick={() => setJours(p)}
                aria-pressed={jours === p}
                className={`rounded-md px-3 py-1 text-[13px] ${jours === p ? "bg-fond-survol font-medium" : "text-doux hover:text-texte"}`}
              >
                {p} jours
              </button>
            ))}
          </div>}
        </div>

        <div role="tablist" aria-label="Vues du tableau de bord" className="flex gap-5 border-b border-bordure text-sm">
          {(
            [
              ["apercu", "Vue d'ensemble"],
              ["historique", "Historique des publications"],
            ] as const
          ).map(([cle, libelle]) => (
            <button
              key={cle}
              role="tab"
              aria-selected={vue === cle}
              onClick={() => setVue(cle)}
              className={`-mb-px border-b-2 pb-2.5 transition-colors ${
                vue === cle ? "border-accent font-medium text-texte" : "border-transparent text-doux hover:text-texte"
              }`}
            >
              {libelle}
            </button>
          ))}
        </div>

        {vue === "historique" ? (
          <div className="entree-page"><Historique /></div>
        ) : (
          <div className="entree-page space-y-8">
            {tdb.error && (
              <p className="text-sm text-erreur">Le tableau de bord n'a pas pu être chargé. Réessayez dans un instant.</p>
            )}
            {!d ? (
              !tdb.error && <p className="text-sm text-doux">Chargement…</p>
            ) : (
              <>
                <Missions d={d} />
                <Reseaux />
                <Utilisation />
                <Frise jours={jours} />
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function Tuiles({ tuiles }: { tuiles: { libelle: string; valeur: string; detail?: string }[] }) {
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      {tuiles.map((t) => (
        <div key={t.libelle} className="rounded-lg border border-bordure bg-fond p-4">
          <p className="text-[13px] text-doux">{t.libelle}</p>
          <p className="mt-1 text-2xl font-semibold tracking-tight tabular-nums">{t.valeur}</p>
          {t.detail && <p className="mt-0.5 text-xs text-doux">{t.detail}</p>}
        </div>
      ))}
    </div>
  );
}

function Missions({ d }: { d: Donnees }) {
  const m = d.missions;
  const joueurs = useJoueurs();
  const finies = m.terminees + m.echecs;
  return (
    <section aria-labelledby="titre-missions-tdb" className="space-y-4">
      <h2 id="titre-missions-tdb" className="text-lg font-semibold tracking-tight">
        Vos missions
      </h2>
      <Tuiles
        tuiles={[
          { libelle: "Missions confiées", valeur: nombre.format(m.total), detail: m.en_cours ? `${m.en_cours} en cours` : undefined },
          { libelle: "Réussies", valeur: pourcent(m.terminees, finies), detail: `${m.terminees} livrables prêts` },
          { libelle: "Approuvées par vous", valeur: pourcent(m.approuvees, m.terminees), detail: `${m.approuvees} livrables` },
          { libelle: "Temps moyen", valeur: dureeLisible(m.duree_moyenne), detail: "de la demande au livrable" },
        ]}
      />
      <Histogramme
        titre="Missions par jour"
        unite="mission"
        valeurs={d.par_jour.map((j) => ({ date: j.date, valeur: j.missions }))}
        format={(v) => nombre.format(v)}
      />
      <Barres
        titre="Missions par expert"
        lignes={d.par_expert
          .map((e) => ({
            libelle: `${joueurs[e.agent as Role]?.nom ?? e.agent} · ${METIERS[e.agent as Role]?.court ?? e.agent}`,
            valeur: e.missions,
            detail: `${e.missions} mission${e.missions > 1 ? "s" : ""}, ${e.approuvees} approuvée${e.approuvees > 1 ? "s" : ""}`,
          }))
          .sort((a, b) => b.valeur - a.valeur)}
        vide="Aucune mission sur cette période : confiez-en une depuis l'accueil."
      />
    </section>
  );
}

/** Le budget du mois : part IA consommée et part publicité réservée. */
function Utilisation() {
  const abonnement = useAbonnement();
  return (
    <section aria-labelledby="titre-utilisation" className="space-y-4">
      <h2 id="titre-utilisation" className="text-lg font-semibold tracking-tight">
        Votre budget ce mois-ci
      </h2>
      {abonnement.data ? <JaugeAbonnement d={abonnement.data} /> : <p className="text-sm text-doux">Chargement…</p>}
    </section>
  );
}

function Consommation({ d }: { d: Donnees }) {
  const c = d.consommation;
  return (
    <section aria-labelledby="titre-conso" className="space-y-4">
      <div>
        <h2 id="titre-conso" className="text-lg font-semibold tracking-tight">
          Consommation de l'intelligence artificielle
        </h2>
        <p className="text-sm text-doux">
          Les tokens sont les morceaux de texte lus et écrits par l'IA : ils déterminent son coût.
        </p>
      </div>
      {d.mode === "demo" && (
        <p className="rounded-lg border border-attente/40 bg-attente/5 px-3 py-2 text-sm">
          Démo gratuite : les missions actuelles n'appellent aucune IA et ne consomment donc rien. Seuls les appels
          faits en mode réel apparaissent ici.
        </p>
      )}
      <Budget d={d} />
      <Tuiles
        tuiles={[
          { libelle: "Coût estimé", valeur: dollars(c.cout_usd), detail: `sur ${d.jours} jours` },
          {
            libelle: "Tokens utilisés",
            valeur: compact.format(c.tokens_entree + c.tokens_sortie),
            detail: `${compact.format(c.tokens_entree)} lus · ${compact.format(c.tokens_sortie)} écrits`,
          },
          { libelle: "Recherches web", valeur: nombre.format(c.recherches_web), detail: "pour des informations récentes" },
          {
            libelle: "Coût moyen d'une mission",
            valeur: c.cout_par_mission === null ? "—" : dollars(c.cout_par_mission),
            detail: `${nombre.format(c.appels)} appels à l'IA`,
          },
        ]}
      />
      <Histogramme
        titre="Coût estimé par jour"
        unite="dollar"
        valeurs={d.par_jour.map((j) => ({ date: j.date, valeur: j.cout_usd }))}
        format={dollars}
      />
      <Barres
        titre="Où part la consommation"
        lignes={d.par_source.map((s) => ({
          libelle: SOURCES[s.cle] ?? s.cle,
          valeur: s.cout_usd,
          detail: `${dollars(s.cout_usd)} · ${compact.format(s.tokens_entree + s.tokens_sortie)} tokens`,
        }))}
        vide="Rien de consommé sur cette période."
      />
      <details className="rounded-lg border border-bordure bg-fond">
        <summary className="cursor-pointer px-4 py-3 text-sm text-doux">Avancé : détail par modèle</summary>
        <DetailModeles postes={d.par_modele} sansPrix={c.appels_sans_prix} />
      </details>
      <p className="text-xs text-doux">
        Coûts estimés d'après les prix publics des modèles : votre facture peut varier légèrement. Le solde de crédits
        restant chez chaque fournisseur se consulte dans sa propre console.
      </p>
    </section>
  );
}

function Budget({ d }: { d: Donnees }) {
  const { budget_mensuel: budget, cout_mois: depense } = d.consommation;
  const mois = new Date().toLocaleDateString("fr-FR", { month: "long" });
  if (!budget) {
    return (
      <p className="text-[13px] text-doux">
        Dépensé en {mois} : <b className="text-texte">{dollars(depense)}</b>. Aucun budget mensuel n'est défini (réglage
        BUDGET_MENSUEL_USD).
      </p>
    );
  }
  const part = depense / budget;
  const etat =
    part >= 1
      ? { texte: "Budget dépassé", couleur: "bg-erreur", icone: "⛔" }
      : part >= 0.8
        ? { texte: "Bientôt atteint", couleur: "bg-attente", icone: "⚠" }
        : { texte: "Dans le budget", couleur: "bg-succes", icone: "✓" };
  return (
    <div className="rounded-lg border border-bordure bg-fond p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
        <span>
          Budget de {mois} : <b>{dollars(depense)}</b> dépensés sur {dollars(budget)}
        </span>
        <span className="text-doux">
          <span aria-hidden>{etat.icone}</span> {etat.texte} · reste {dollars(Math.max(0, budget - depense))}
        </span>
      </div>
      <div
        role="meter"
        aria-label="Budget mensuel consommé"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(Math.min(part, 1) * 100)}
        aria-valuetext={`${Math.round(part * 100)} % du budget mensuel`}
        className="mt-2 h-2 overflow-hidden rounded-full bg-fond-survol"
      >
        <div className={`h-full rounded-full ${etat.couleur}`} style={{ width: `${Math.min(part, 1) * 100}%` }} />
      </div>
    </div>
  );
}

/** Histogramme d'une seule série, une barre par jour, avec infobulle et tableau des données. */
function Histogramme({
  titre,
  unite,
  valeurs,
  format,
}: {
  titre: string;
  unite: string;
  valeurs: { date: string; valeur: number }[];
  format: (v: number) => string;
}) {
  const [survol, setSurvol] = useState<number | null>(null);
  const max = Math.max(...valeurs.map((v) => v.valeur), 0);
  const total = valeurs.reduce((n, v) => n + v.valeur, 0);
  const point = survol !== null ? valeurs[survol] : null;
  return (
    <figure className="rounded-lg border border-bordure bg-fond p-4">
      <figcaption className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="text-sm font-medium">{titre}</span>
        <span className="text-xs text-doux tabular-nums" aria-live="polite">
          {point ? `${jourCourt(point.date)} : ${format(point.valeur)}` : `Total : ${format(total)}`}
        </span>
      </figcaption>
      {max === 0 ? (
        <p className="py-8 text-center text-[13px] text-doux">Rien sur cette période.</p>
      ) : (
        <div
          role="img"
          aria-label={`${titre} : total ${format(total)}, maximum ${format(max)} en une journée`}
          className="mt-3 flex h-36 items-end gap-[2px] border-b border-bordure"
          onMouseLeave={() => setSurvol(null)}
        >
          {valeurs.map((v, i) => (
            <div
              key={v.date}
              onMouseEnter={() => setSurvol(i)}
              title={`${jourCourt(v.date)} : ${format(v.valeur)}`}
              className="flex h-full min-w-0 flex-1 items-end justify-center"
            >
              <div
                className={`w-full max-w-8 rounded-t-[4px] ${survol === i ? "bg-accent-fort" : "bg-accent"}`}
                style={{ height: v.valeur ? `${Math.max(2, (v.valeur / max) * 100)}%` : 0 }}
              />
            </div>
          ))}
        </div>
      )}
      {max > 0 && (
        <div className="mt-1 flex justify-between text-[11px] text-doux">
          <span>{jourCourt(valeurs[0].date)}</span>
          <span>{jourCourt(valeurs[valeurs.length - 1].date)}</span>
        </div>
      )}
      <details className="mt-2 text-xs text-doux">
        <summary className="cursor-pointer">Voir les données</summary>
        <table className="mt-2 w-full text-left tabular-nums">
          <thead>
            <tr>
              <th className="py-1 font-medium">Jour</th>
              <th className="py-1 font-medium">{unite === "dollar" ? "Coût estimé" : "Missions"}</th>
            </tr>
          </thead>
          <tbody>
            {valeurs
              .filter((v) => v.valeur)
              .map((v) => (
                <tr key={v.date} className="border-t border-bordure">
                  <td className="py-1">{jourCourt(v.date)}</td>
                  <td className="py-1">{format(v.valeur)}</td>
                </tr>
              ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}

/** Barres horizontales d'une seule série, libellées directement. */
function Barres({
  titre,
  lignes,
  vide,
}: {
  titre: string;
  lignes: { libelle: string; valeur: number; detail: string }[];
  vide: string;
}) {
  const max = Math.max(...lignes.map((l) => l.valeur), 0);
  return (
    <figure className="rounded-lg border border-bordure bg-fond p-4">
      <figcaption className="text-sm font-medium">{titre}</figcaption>
      {lignes.length === 0 || max === 0 ? (
        <p className="py-4 text-[13px] text-doux">{vide}</p>
      ) : (
        <ul className="mt-3 space-y-2.5">
          {lignes.map((l) => (
            <li key={l.libelle} title={l.detail}>
              <div className="flex justify-between gap-3 text-[13px]">
                <span className="truncate">{l.libelle}</span>
                <span className="shrink-0 text-doux tabular-nums">{l.detail}</span>
              </div>
              <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-fond-survol" aria-hidden>
                <div className="h-full rounded-full bg-accent" style={{ width: `${(l.valeur / max) * 100}%` }} />
              </div>
            </li>
          ))}
        </ul>
      )}
    </figure>
  );
}

function DetailModeles({ postes, sansPrix }: { postes: PosteConsommation[]; sansPrix: number }) {
  if (!postes.length) return <p className="border-t border-bordure px-4 py-3 text-[13px] text-doux">Aucun appel.</p>;
  return (
    <div className="overflow-x-auto border-t border-bordure">
      <table className="w-full text-left text-[13px] tabular-nums">
        <thead className="text-doux">
          <tr>
            {["Modèle", "Appels", "Tokens lus", "Tokens écrits", "Recherches", "Coût estimé"].map((t) => (
              <th key={t} className="px-4 py-2 font-medium whitespace-nowrap">
                {t}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {postes.map((p) => (
            <tr key={`${p.fournisseur}-${p.cle}`} className="border-t border-bordure">
              <td className="px-4 py-2 font-mono text-xs">{p.cle}</td>
              <td className="px-4 py-2">{nombre.format(p.appels)}</td>
              <td className="px-4 py-2">{nombre.format(p.tokens_entree)}</td>
              <td className="px-4 py-2">{nombre.format(p.tokens_sortie)}</td>
              <td className="px-4 py-2">{nombre.format(p.recherches_web)}</td>
              <td className="px-4 py-2">{dollars(p.cout_usd)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {sansPrix > 0 && (
        <p className="px-4 py-2 text-xs text-doux">
          {sansPrix} appel{sansPrix > 1 ? "s" : ""} sans prix connu (modèle absent des prix publics) : non compté
          {sansPrix > 1 ? "s" : ""} dans le coût.
        </p>
      )}
    </div>
  );
}

const NOMS_RESEAUX: Record<Reseau, string> = { facebook: "Facebook", instagram: "Instagram", linkedin: "LinkedIn", tiktok: "TikTok" };
const REGIES: Record<string, string> = { google: "Google Ads", meta: "Meta Ads", linkedin: "LinkedIn Ads" };

/** Réseaux sociaux et publicité : toutes les plateformes connectées, au même endroit. */
function Reseaux() {
  const stats = useQuery({ queryKey: ["stats-reseaux"], queryFn: api.statistiquesReseaux, refetchInterval: 5 * 60_000 });
  const campagnes = useQuery({ queryKey: ["campagnes"], queryFn: api.campagnes });
  const publications = useQuery({ queryKey: ["publications"], queryFn: () => api.publications() });
  const parRegie = Object.entries(
    (campagnes.data ?? []).reduce<Record<string, { campagnes: number; cout: number; clics: number }>>((acc, c) => {
      const r = (acc[c.plateforme] ??= { campagnes: 0, cout: 0, clics: 0 });
      r.campagnes += 1;
      r.cout += c.cout ?? 0;
      r.clics += c.clics ?? 0;
      return acc;
    }, {}),
  );
  const publiees = publications.data?.filter((p) => p.statut === "publiee").length ?? 0;
  const programmees = publications.data?.filter((p) => p.statut === "programmee").length ?? 0;

  return (
    <section aria-labelledby="titre-reseaux" className="space-y-4">
      <div>
        <h2 id="titre-reseaux" className="text-lg font-semibold tracking-tight">
          Réseaux sociaux et publicité
        </h2>
        <p className="text-sm text-doux">
          {publiees} post{publiees > 1 ? "s" : ""} publié{publiees > 1 ? "s" : ""} depuis Simplmarket
          {programmees ? `, ${programmees} programmé${programmees > 1 ? "s" : ""}` : ""}.
        </p>
      </div>
      {stats.data?.erreurs.map((e) => (
        <p key={e} className="text-sm text-erreur">
          {e}
        </p>
      ))}
      {stats.data && stats.data.plateformes.length === 0 ? (
        <p className="rounded-lg border border-bordure bg-fond p-4 text-[13px] text-doux">
          Connectez Facebook, Instagram, LinkedIn ou TikTok dans l'onglet Connecteurs pour suivre ici vos abonnés et vos
          interactions.
        </p>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {stats.data?.plateformes.map((p) => (
            <div key={p.plateforme} className="rounded-lg border border-bordure bg-fond p-4">
              <p className="text-[13px] text-doux">
                {NOMS_RESEAUX[p.plateforme]} · {p.compte}
              </p>
              <p className="mt-1 text-2xl font-semibold tracking-tight tabular-nums">{nombre.format(p.abonnes)}</p>
              <p className="text-xs text-doux">
                abonnés · {nombre.format(p.interactions)} interactions
                {p.posts_recents !== null ? ` sur les ${p.posts_recents} derniers posts` : ""}
              </p>
            </div>
          ))}
        </div>
      )}
      <Barres
        titre="Dépenses publicitaires (30 derniers jours)"
        lignes={parRegie.map(([regie, r]) => ({
          libelle: REGIES[regie] ?? regie,
          valeur: r.cout,
          // Montants dans la devise de chaque compte publicitaire.
          detail: `${r.cout.toFixed(2)} dépensés · ${nombre.format(r.clics)} clics · ${r.campagnes} campagne${r.campagnes > 1 ? "s" : ""}`,
        }))}
        vide="Aucune dépense publicitaire : les campagnes créées restent en pause tant que vous ne les activez pas."
      />
    </section>
  );
}
