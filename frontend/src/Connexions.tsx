import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type CampagneAds, type CompteReseau, type PageSpeed } from "./api";
import { boutonPrincipal, boutonSecondaire, ilYA } from "./ui";

const carte = "overflow-hidden rounded-lg border border-bordure bg-fond";
const champ =
  "h-9 w-full rounded-md border border-bordure bg-fond px-3 text-sm outline-none focus:border-bordure-forte";

const RETOURS: Record<string, string> = {
  ok: "Compte Google connecté.",
  refus: "Connexion Google annulée.",
  erreur: "La connexion Google a échoué : réessayez.",
};

const NOMS_COMPTES: Record<string, string> = { meta: "Meta", linkedin: "LinkedIn", tiktok: "TikTok" };

/** Les comptes externes regroupés : Google, Meta (Facebook, Instagram, Meta Ads) et LinkedIn. */
export default function Connexions({
  retourGoogle,
  retourReseau,
}: {
  retourGoogle: string | null;
  retourReseau: { plateforme: string; valeur: string } | null;
}) {
  return (
    <div className="flex-1 overflow-y-auto bg-fond">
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
        {retourReseau && (
          <p
            className={`rounded-lg border px-3 py-2 text-sm ${
              retourReseau.valeur === "ok" ? "border-succes/40 bg-succes/5" : "border-erreur/40 bg-erreur/5 text-erreur"
            }`}
          >
            {retourReseau.valeur === "ok"
              ? `Compte ${NOMS_COMPTES[retourReseau.plateforme] ?? ""} connecté : choisissez ci-dessous les comptes à utiliser.`
              : retourReseau.valeur === "refus"
                ? "Connexion annulée."
                : "La connexion a échoué : réessayez."}
          </p>
        )}
        <CompteGoogle />
        <ComptesReseaux />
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
  const campagnes = useQuery({ queryKey: ["campagnes"], queryFn: api.campagnes });
  return (
    <section className={carte}>
      <div className="p-6 pb-4">
        <h2 className="text-lg font-semibold tracking-tight">Campagnes publicitaires</h2>
        <p className="mt-1 text-sm text-doux">
          Google Ads, Meta Ads et LinkedIn Ads, créées par l'agent Publicité à partir d'un plan approuvé, toujours en
          pause ou en brouillon : vous les activez dans la régie après vérification. Résultats des 30 derniers jours.
        </p>
      </div>
      <ul className="divide-y divide-bordure border-t border-bordure">
        {campagnes.data?.map((c) => <Campagne key={c.id} c={c} />)}
        {campagnes.data?.length === 0 && (
          <li className="px-6 py-4 text-sm text-doux">
            Aucune campagne pour l'instant : approuvez un plan de l'agent Publicité, puis choisissez la régie.
          </li>
        )}
      </ul>
    </section>
  );
}

const STATUTS: Record<string, string> = {
  PAUSED: "En pause",
  ENABLED: "Active",
  ACTIVE: "Active",
  REMOVED: "Supprimée",
  DRAFT: "Brouillon",
};
const REGIES: Record<string, string> = { google: "Google Ads", meta: "Meta Ads", linkedin: "LinkedIn Ads" };

function Campagne({ c }: { c: CampagneAds & { plateforme: string; lien: string } }) {
  return (
    <li className="space-y-2 px-6 py-4 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className="rounded border border-bordure px-1.5 py-0.5 text-xs">{REGIES[c.plateforme] ?? c.plateforme}</span>
        <span className="font-medium">{c.nom}</span>
        {c.statut && (
          <span className="rounded-full border border-bordure px-2 py-0.5 text-xs text-doux">
            {STATUTS[c.statut] ?? c.statut}
          </span>
        )}
        {c.lien && (
          <a href={c.lien} target="_blank" rel="noreferrer" className="ml-auto text-[13px] underline">
            Ouvrir dans {REGIES[c.plateforme]}
          </a>
        )}
      </div>
      <p className="text-[13px] text-doux">
        {c.plan.budget_quotidien_eur} / jour · {c.plan.titres.length} titres ·
        créée {ilYA(c.cree_le)}
        {c.impressions !== null &&
          ` · ${c.impressions} impressions, ${c.clics} clics, ${c.cout?.toFixed(2)} dépensés` +
            (c.conversions !== null ? `, ${c.conversions} conversions` : "")}
      </p>
    </li>
  );
}

/** Meta (Page Facebook, Instagram professionnel, Meta Ads) et LinkedIn (page entreprise, LinkedIn Ads). */
function ComptesReseaux() {
  const comptes = useQuery({ queryKey: ["reseaux"], queryFn: api.reseaux });
  return (
    <>
      {comptes.data?.map((c) => <CarteReseau key={c.plateforme} c={c} />)}
      {comptes.error && <p className="text-sm text-erreur">Les comptes de réseaux sociaux n'ont pas pu être chargés.</p>}
    </>
  );
}

const DESCRIPTIONS: Record<string, string> = {
  meta: "Publiez sur votre Page Facebook et votre compte Instagram professionnel, répondez aux commentaires et messages, et préparez vos campagnes Meta Ads (en pause).",
  linkedin: "Publiez sur la page LinkedIn de votre entreprise, répondez aux commentaires et préparez vos campagnes LinkedIn Ads (en brouillon).",
  tiktok: "Envoyez vos posts (vidéo ou photos) en brouillon dans votre appli TikTok, puis publiez-les d'un geste ; suivez vos abonnés et vos j'aime. TikTok ne permet pas de répondre aux commentaires depuis une autre application.",
};

function CarteReseau({ c }: { c: CompteReseau }) {
  const client = useQueryClient();
  const maj = (donnees: CompteReseau[]) => client.setQueryData(["reseaux"], donnees);
  const choisir = useMutation({
    mutationFn: (choix: { page_id?: string; organisation?: string; compte_pub?: string }) =>
      api.choisirCompteReseau(c.plateforme, choix),
    onSuccess: maj,
  });
  const deconnecter = useMutation({
    mutationFn: () => api.deconnecterReseau(c.plateforme),
    onSuccess: () => client.invalidateQueries({ queryKey: ["reseaux"] }),
  });
  const expire = c.expire_le ? new Date(c.expire_le) : null;
  const pageChoisie = c.options.pages?.find((p) => p.nom === c.choix.page);

  return (
    <section className={carte}>
      <div className="space-y-4 p-6">
        <div>
          <h2 className="text-lg font-semibold tracking-tight">{c.nom}</h2>
          <p className="mt-1 text-sm text-doux">{DESCRIPTIONS[c.plateforme]}</p>
        </div>
        {!c.configure ? (
          <p className="rounded-lg border border-attente/40 bg-attente/5 px-3 py-2 text-sm">
            Application {NOMS_COMPTES[c.plateforme]} non configurée : renseignez ses identifiants dans .env (voir
            .env.example).
          </p>
        ) : !c.connecte ? (
          <a href={`/api/reseaux/${c.plateforme}/connexion`} className={boutonPrincipal}>
            Connecter {NOMS_COMPTES[c.plateforme]}
          </a>
        ) : (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-3 text-sm">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-succes" /> Connecté{c.compte && ` : ${c.compte}`}
              </span>
              {expire && <span className="text-xs text-doux">jusqu'au {expire.toLocaleDateString("fr-FR")}</span>}
              <a href={`/api/reseaux/${c.plateforme}/connexion`} className="text-[13px] text-doux underline">
                Reconnecter
              </a>
              <button
                onClick={() => deconnecter.mutate()}
                disabled={deconnecter.isPending}
                className={`${boutonSecondaire} ml-auto h-8 text-[13px]`}
              >
                Déconnecter
              </button>
            </div>
            {c.erreur && <p className="text-sm text-erreur">{c.erreur}</p>}
            {c.plateforme === "meta" && (
              <label className="block space-y-1.5">
                <span className="text-[13px] text-doux">Page Facebook (et son compte Instagram lié)</span>
                <select
                  value={pageChoisie?.id ?? ""}
                  onChange={(e) => e.target.value && choisir.mutate({ page_id: e.target.value })}
                  className={champ}
                >
                  <option value="">Choisir une page</option>
                  {c.options.pages?.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.nom}
                      {p.instagram ? ` · Instagram @${p.instagram.username}` : " · pas d'Instagram lié"}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {c.plateforme === "linkedin" && (
              <label className="block space-y-1.5">
                <span className="text-[13px] text-doux">Page entreprise LinkedIn</span>
                <select
                  value={c.options.organisations?.find((o) => o.nom === c.choix.organisation)?.id ?? ""}
                  onChange={(e) => e.target.value && choisir.mutate({ organisation: e.target.value })}
                  className={champ}
                >
                  <option value="">Choisir une page</option>
                  {c.options.organisations?.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.nom}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {c.plateforme !== "tiktok" && (
              <label className="block space-y-1.5">
                <span className="text-[13px] text-doux">Compte publicitaire</span>
                <select
                  value={c.choix.compte_pub ?? ""}
                  onChange={(e) => e.target.value && choisir.mutate({ compte_pub: e.target.value })}
                  className={champ}
                >
                  <option value="">Choisir un compte</option>
                  {c.options.comptes_pub?.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.nom}
                      {a.devise ? ` (${a.devise})` : ""}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {choisir.error && <p className="text-sm text-erreur">{choisir.error.message}</p>}
          </div>
        )}
      </div>
      {c.connecte && (
        <div className="grid gap-px border-t border-bordure bg-bordure text-[13px] sm:grid-cols-3">
          {(c.plateforme === "meta"
            ? [
                ["Facebook", c.choix.page],
                ["Instagram", c.choix.instagram],
                ["Meta Ads", c.choix.compte_pub],
              ]
            : c.plateforme === "tiktok"
              ? [["Compte TikTok", c.choix.compte]]
              : [
                  ["Page", c.choix.organisation],
                  ["LinkedIn Ads", c.choix.compte_pub],
                ]
          ).map(([libelle, valeur]) => (
            <Etat key={libelle} ok={!!valeur} libelle={libelle!} detail={valeur ?? "à choisir"} />
          ))}
        </div>
      )}
    </section>
  );
}
