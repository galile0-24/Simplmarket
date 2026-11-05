import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type CampagneAds, type PageSpeed } from "./api";
import { boutonPrincipal, boutonSecondaire, ilYA } from "./ui";

const carte = "overflow-hidden rounded-lg border border-bordure bg-fond";
const champ =
  "h-9 w-full rounded-md border border-bordure bg-fond px-3 text-sm outline-none focus:border-bordure-forte";

const RETOURS: Record<string, string> = {
  ok: "Compte Google connecté.",
  refus: "Connexion Google annulée.",
  erreur: "La connexion Google a échoué : réessayez.",
};

/** Les comptes externes des agents : Google (Search Console pour Messi, Google Ads pour Cristiano). */
export default function Connexions({ retourGoogle }: { retourGoogle: string | null }) {
  return (
    <div className="flex-1 overflow-y-auto bg-fond-doux">
      <div className="mx-auto max-w-3xl space-y-6 px-4 py-10">
        <div>
          <h1 className="text-3xl font-semibold tracking-tighter">Connexions</h1>
          <p className="mt-2 text-doux">
            Les comptes que les agents utilisent pour mesurer et agir. Rien n'est publié ni dépensé sans votre accord.
          </p>
        </div>
        {retourGoogle && RETOURS[retourGoogle] && (
          <p
            className={`rounded-lg border px-3 py-2 text-sm ${
              retourGoogle === "ok" ? "border-succes/40 bg-succes/5" : "border-erreur/40 bg-erreur/5 text-erreur"
            }`}
          >
            {RETOURS[retourGoogle]}
          </p>
        )}
        <CompteGoogle />
        <TestPageSpeed />
        <Campagnes />
      </div>
    </div>
  );
}

function CompteGoogle() {
  const client = useQueryClient();
  const google = useQuery({ queryKey: ["google"], queryFn: api.google });
  const rafraichir = (donnees?: unknown) =>
    donnees ? client.setQueryData(["google"], donnees) : client.invalidateQueries({ queryKey: ["google"] });
  const choisir = useMutation({ mutationFn: api.choisirSiteGoogle, onSuccess: rafraichir });
  const deconnecter = useMutation({ mutationFn: api.deconnecterGoogle, onSuccess: () => rafraichir() });
  const g = google.data;

  return (
    <section className={carte}>
      <div className="space-y-4 p-6">
        <div>
          <h2 className="text-lg font-semibold tracking-tight">Compte Google</h2>
          <p className="mt-1 text-sm text-doux">
            Search Console donne à l'agent SEO vos vraies requêtes, clics et positions. Google Ads permet à l'agent
            Publicité de créer ses campagnes, toujours en pause.
          </p>
        </div>

        {!g ? (
          <p className="text-sm text-doux">Chargement…</p>
        ) : !g.configure ? (
          <p className="rounded-lg border border-attente/40 bg-attente/5 px-3 py-2 text-sm">
            Application Google non configurée : renseignez <code className="font-mono text-xs">GOOGLE_CLIENT_ID</code> et{" "}
            <code className="font-mono text-xs">GOOGLE_CLIENT_SECRET</code> dans .env (voir .env.example).
          </p>
        ) : !g.connecte ? (
          <a href="/api/google/connexion" className={boutonPrincipal}>
            Connecter un compte Google
          </a>
        ) : (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-3 text-sm">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-succes" /> Connecté{g.email && ` : ${g.email}`}
              </span>
              <button
                onClick={() => deconnecter.mutate()}
                disabled={deconnecter.isPending}
                className={`${boutonSecondaire} ml-auto h-8 text-[13px]`}
              >
                Déconnecter
              </button>
            </div>
            {g.erreur && <p className="text-sm text-erreur">{g.erreur}</p>}
            <label className="block space-y-1.5">
              <span className="text-[13px] text-doux">Propriété Search Console analysée par l'agent SEO</span>
              <select
                value={g.site_search_console}
                onChange={(e) => choisir.mutate(e.target.value)}
                disabled={choisir.isPending}
                className={champ}
              >
                <option value="">Aucune</option>
                {g.sites.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </label>
            {g.sites.length === 0 && !g.erreur && (
              <p className="text-[13px] text-doux">Aucune propriété Search Console vérifiée sur ce compte.</p>
            )}
          </div>
        )}
      </div>
      {g && (
        <div className="grid gap-px border-t border-bordure bg-bordure text-[13px] sm:grid-cols-2">
          <Etat ok={g.connecte && !!g.site_search_console} libelle="Search Console" detail="lecture seule" />
          <Etat
            ok={g.connecte && g.ads_configure}
            libelle="Google Ads"
            detail={g.ads_configure ? "campagnes créées en pause" : "GOOGLE_ADS_DEVELOPER_TOKEN et CUSTOMER_ID manquants"}
          />
        </div>
      )}
    </section>
  );
}

function Etat({ ok, libelle, detail }: { ok: boolean; libelle: string; detail: string }) {
  return (
    <div className="flex items-center gap-2 bg-fond-doux px-6 py-3">
      <span className={`h-2 w-2 shrink-0 rounded-full ${ok ? "bg-succes" : "bg-bordure-forte"}`} />
      <span className="font-medium whitespace-nowrap">{libelle}</span>
      <span className="truncate text-doux">· {detail}</span>
    </div>
  );
}

/** PageSpeed fonctionne sans connexion : c'est la mesure que l'agent SEO joint à chaque audit. */
function TestPageSpeed() {
  const [url, setUrl] = useState("https://");
  const analyse = useMutation({ mutationFn: api.pagespeed });
  return (
    <section className={`${carte} space-y-4 p-6`}>
      <div>
        <h2 className="text-lg font-semibold tracking-tight">PageSpeed Insights</h2>
        <p className="mt-1 text-sm text-doux">
          Sans connexion. L'agent SEO l'utilise automatiquement sur les URL de vos demandes (ou votre site).
        </p>
      </div>
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          analyse.mutate(url);
        }}
      >
        <input value={url} onChange={(e) => setUrl(e.target.value)} className={champ} />
        <button type="submit" disabled={analyse.isPending || !/^https?:\/\/.+/.test(url)} className={boutonSecondaire}>
          {analyse.isPending ? "Analyse…" : "Analyser"}
        </button>
      </form>
      {analyse.error && <p className="text-sm text-erreur">{analyse.error.message}</p>}
      {analyse.data && <ResultatPageSpeed d={analyse.data} />}
    </section>
  );
}

function ResultatPageSpeed({ d }: { d: PageSpeed }) {
  const chiffres = [
    { libelle: "Performance", valeur: d.performance === null ? "—" : `${d.performance}/100` },
    { libelle: "SEO technique", valeur: d.seo === null ? "—" : `${d.seo}/100` },
    { libelle: "LCP", valeur: d.lcp_ms !== null ? `${(d.lcp_ms / 1000).toFixed(1)} s` : (d.lcp_labo ?? "—") },
    { libelle: "CLS", valeur: d.cls === null ? "—" : d.cls.toFixed(2) },
  ];
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 overflow-hidden rounded-lg border border-bordure sm:grid-cols-4">
        {chiffres.map((c, i) => (
          <div key={c.libelle} className={`p-3 ${i ? "border-l border-bordure" : ""}`}>
            <p className="text-xs text-doux">{c.libelle}</p>
            <p className="mt-0.5 text-lg font-semibold tabular-nums">{c.valeur}</p>
          </div>
        ))}
      </div>
      {d.pistes.length > 0 && (
        <ul className="space-y-1 text-[13px]">
          {d.pistes.map((p) => (
            <li key={p.titre} className="flex justify-between gap-3">
              <span>{p.titre}</span>
              <span className="shrink-0 text-doux">−{p.gain_ms} ms</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Campagnes() {
  const campagnes = useQuery({ queryKey: ["campagnes-ads"], queryFn: api.campagnesAds });
  return (
    <section className={carte}>
      <div className="p-6 pb-4">
        <h2 className="text-lg font-semibold tracking-tight">Campagnes Google Ads</h2>
        <p className="mt-1 text-sm text-doux">
          Créées par l'agent Publicité à partir d'un livrable approuvé, en pause. Activez-les dans Google Ads après
          vérification. Résultats des 30 derniers jours.
        </p>
      </div>
      <ul className="divide-y divide-bordure border-t border-bordure">
        {campagnes.data?.map((c) => <Campagne key={c.id} c={c} />)}
        {campagnes.data?.length === 0 && (
          <li className="px-6 py-4 text-sm text-doux">
            Aucune campagne pour l'instant : approuvez un plan de l'agent Publicité, puis « Créer dans Google Ads ».
          </li>
        )}
      </ul>
    </section>
  );
}

const STATUTS: Record<string, string> = { PAUSED: "En pause", ENABLED: "Active", REMOVED: "Supprimée" };

function Campagne({ c }: { c: CampagneAds }) {
  const id = c.ressource.split("/").at(-1);
  return (
    <li className="space-y-2 px-6 py-4 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{c.nom}</span>
        {c.statut && (
          <span className="rounded-full border border-bordure px-2 py-0.5 text-xs text-doux">
            {STATUTS[c.statut] ?? c.statut}
          </span>
        )}
        <a
          href={`https://ads.google.com/aw/campaigns?campaignId=${id}`}
          target="_blank"
          rel="noreferrer"
          className="ml-auto text-[13px] underline"
        >
          Ouvrir dans Google Ads
        </a>
      </div>
      <p className="text-[13px] text-doux">
        {c.plan.budget_quotidien_eur} / jour · {c.plan.mots_cles.length} mots-clés · {c.plan.titres.length} titres ·
        créée {ilYA(c.cree_le)}
        {c.impressions !== null &&
          ` · ${c.impressions} impressions, ${c.clics} clics, ${c.cout?.toFixed(2)} dépensés, ${c.conversions} conversions`}
      </p>
    </li>
  );
}
