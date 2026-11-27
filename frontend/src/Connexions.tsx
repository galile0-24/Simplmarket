import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type CampagneAds, type CompteReseau, type EtatBrevo, type PageFacebook, type PageSpeed } from "./api";
import { boutonPrincipal, boutonSecondaire, ilYA } from "./ui";
import {
  GROUPES,
  useConnecteurs,
  type CleConnecteur,
  type Connecteur,
  type EtatConnecteur,
  type Groupe,
} from "./connecteurs";

const carte = "overflow-hidden rounded-lg border border-bordure bg-fond";
const champ =
  "h-9 w-full rounded-md border border-bordure bg-fond px-3 text-sm outline-none focus:border-bordure-forte";

const RETOURS: Record<string, string> = {
  ok: "Compte Google connecté.",
  refus: "Connexion Google annulée.",
  erreur: "La connexion Google a échoué : réessayez.",
};

const NOMS_COMPTES: Record<string, string> = { meta: "Meta", linkedin: "LinkedIn", tiktok: "TikTok" };

/** Les connecteurs, à la manière d'un catalogue : ceux qui sont branchés, puis ceux qu'on peut ajouter. */
export default function Connexions({
  retourGoogle,
  retourReseau,
}: {
  retourGoogle: string | null;
  retourReseau: { plateforme: string; valeur: string } | null;
}) {
  const { charge, liste } = useConnecteurs();
  const [groupe, setGroupe] = useState<Groupe | "tous">("tous");
  // Au retour d'une connexion, la carte du compte s'ouvre directement pour choisir la page.
  const [ouvert, setOuvert] = useState<CleConnecteur | null>(
    retourReseau?.valeur === "ok"
      ? (retourReseau.plateforme as CleConnecteur)
      : retourGoogle === "ok"
        ? "search_console"
        : null,
  );
  const visibles = liste.filter((c) => groupe === "tous" || c.groupe === groupe);
  const branches = visibles.filter((c) => c.etat === "connecte" || c.etat === "a_choisir");
  // Ce qu'on peut connecter tout de suite d'abord, puis ce qui arrive bientôt.
  const autres = visibles
    .filter((c) => !branches.includes(c))
    .sort((a, b) => Number(a.etat !== "disponible") - Number(b.etat !== "disponible"));

  return (
    <div className="flex-1 overflow-y-auto bg-fond">
      <div className="mx-auto max-w-4xl space-y-6 px-4 py-10">
        <div>
          <h1 className="text-3xl font-semibold tracking-tighter">Connecteurs</h1>
          <p className="mt-2 text-doux">
            Les outils et comptes avec lesquels vos experts travaillent. Connectez-en un : chaque expert concerné
            pourra s'en servir. Rien n'est publié, modifié ni dépensé sans votre accord.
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

        <div role="tablist" aria-label="Groupes de connecteurs" className="flex flex-wrap gap-2">
          {GROUPES.map((g) => (
            <button
              key={g.cle}
              role="tab"
              aria-selected={groupe === g.cle}
              onClick={() => setGroupe(g.cle)}
              className={`rounded-full border px-3.5 py-1.5 text-[13px] transition-colors ${
                groupe === g.cle
                  ? "border-texte bg-texte text-inverse"
                  : "border-bordure text-doux hover:border-bordure-forte hover:text-texte"
              }`}
            >
              {g.libelle}
            </button>
          ))}
        </div>

        {!charge ? (
          <p className="text-sm text-doux">Chargement…</p>
        ) : (
          <>
            {branches.length > 0 && (
              <Grille titre={`Connecté · ${branches.length}`}>
                {branches.map((c) => (
                  <CarteConnecteur
                    key={c.cle}
                    c={c}
                    ouvert={ouvert === c.cle}
                    basculer={() => setOuvert(ouvert === c.cle ? null : c.cle)}
                  />
                ))}
              </Grille>
            )}
            {autres.length > 0 && (
              <Grille titre={`Disponibles à la connexion · ${autres.length}`}>
                {autres.map((c) => (
                  <CarteConnecteur
                    key={c.cle}
                    c={c}
                    ouvert={ouvert === c.cle}
                    basculer={() => setOuvert(ouvert === c.cle ? null : c.cle)}
                  />
                ))}
              </Grille>
            )}
          </>
        )}

        {(groupe === "tous" || groupe === "pub") && <Campagnes />}
      </div>
    </div>
  );
}

function Grille({ titre, children }: { titre: string; children: React.ReactNode }) {
  return (
    <section className="space-y-3">
      <h2 className="text-lg font-semibold tracking-tight">{titre}</h2>
      <div className="grid gap-3 sm:grid-cols-2">{children}</div>
    </section>
  );
}

export function Sigle({ c, taille = "h-9 w-9 text-[13px]" }: { c: Connecteur; taille?: string }) {
  return (
    <span
      aria-hidden
      style={{ background: c.couleur }}
      className={`flex shrink-0 items-center justify-center rounded-lg font-semibold text-white ${taille}`}
    >
      {c.sigle}
    </span>
  );
}

/** Une carte du catalogue ; une fois connectée, elle s'ouvre sur ses réglages (page, compte publicitaire…). */
function CarteConnecteur({
  c,
  ouvert,
  basculer,
}: {
  c: Connecteur & EtatConnecteur;
  ouvert: boolean;
  basculer: () => void;
}) {
  const branche = c.etat === "connecte" || c.etat === "a_choisir";
  return (
    <div className={`${carte} flex flex-col ${ouvert ? "sm:col-span-2" : ""}`}>
      <div className="flex items-start gap-3 p-4">
        <Sigle c={c} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-medium">{c.nom}</h3>
            {c.etat === "connecte" && (
              <span className="rounded-full bg-succes/15 px-2 py-0.5 text-[11px] font-medium text-succes">Connecté</span>
            )}
            {c.etat === "a_choisir" && (
              <span className="rounded-full bg-attente/15 px-2 py-0.5 text-[11px] font-medium">{c.detail}</span>
            )}
          </div>
          <p className="mt-0.5 text-[13px] text-doux">{c.description}</p>
          {c.etat === "connecte" && c.detail && <p className="mt-1 truncate text-xs text-doux">{c.detail}</p>}
        </div>
        {branche ? (
          <button
            onClick={basculer}
            aria-expanded={ouvert}
            className={`${boutonSecondaire} h-8 shrink-0 text-[13px]`}
          >
            {ouvert ? "Fermer" : "Gérer"}
          </button>
        ) : c.etat === "disponible" && c.connexion ? (
          <a href={c.connexion} className={`${boutonSecondaire} h-8 shrink-0 text-[13px]`}>
            Connecter
          </a>
        ) : c.etat === "disponible" ? (
          // Connexion par clé (Brevo) : le formulaire s'ouvre dans la carte.
          <button onClick={basculer} aria-expanded={ouvert} className={`${boutonSecondaire} h-8 shrink-0 text-[13px]`}>
            {ouvert ? "Fermer" : "Connecter"}
          </button>
        ) : (
          <span className="shrink-0 rounded-full border border-bordure px-2 py-0.5 text-[11px] text-doux">
            {c.etat === "bientot" ? "Bientôt" : "Bientôt disponible"}
          </span>
        )}
      </div>
      {ouvert && <div className="border-t border-bordure">{reglages(c.cle)}</div>}
    </div>
  );
}

function reglages(cle: CleConnecteur) {
  switch (cle) {
    case "meta":
    case "meta_ads":
      return <ReglagesReseau plateforme="meta" />;
    case "linkedin":
    case "linkedin_ads":
      return <ReglagesReseau plateforme="linkedin" />;
    case "tiktok":
      return <ReglagesReseau plateforme="tiktok" />;
    case "page_facebook":
      return <EditeurPage />;
    case "search_console":
    case "google_ads":
      return <CompteGoogle />;
    case "pagespeed":
      return <TestPageSpeed />;
    case "brevo":
      return <ReglagesBrevo />;
    default:
      return null;
  }
}

function ReglagesReseau({ plateforme }: { plateforme: string }) {
  const comptes = useQuery({ queryKey: ["reseaux"], queryFn: api.reseaux });
  const c = comptes.data?.find((r) => r.plateforme === plateforme);
  return c ? <CarteReseau c={c} /> : null;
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
    <section>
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
            La connexion Google n'est pas encore disponible. Elle sera activée prochainement.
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
            detail={g.ads_configure ? "campagnes créées en pause" : "bientôt disponible"}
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
    <section className="space-y-4 p-6">
      <p className="text-sm text-doux">
        L'expert SEO l'utilise automatiquement sur les adresses de vos demandes, ou sur votre site.
      </p>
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
const REGIES: Record<string, string> = {
  google: "Google Ads",
  meta: "Meta Ads",
  linkedin: "LinkedIn Ads",
  brevo: "E-mail Brevo",
};

function Campagne({ c }: { c: CampagneAds & { plateforme: string; lien: string; ouvertures?: number | null } }) {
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
      {c.plateforme === "brevo" ? (
        <p className="text-[13px] text-doux">
          {String(c.plan.liste ?? "")} · {c.plan.programmee ? `programmée le ${new Date(String(c.plan.programmee)).toLocaleString("fr-FR")}` : `envoyée ${ilYA(c.cree_le)}`}
          {c.impressions !== null && ` · ${c.impressions} délivrés, ${c.ouvertures ?? 0} ouvertures, ${c.clics} clics`}
        </p>
      ) : (
        <p className="text-[13px] text-doux">
          {c.plan.budget_quotidien_eur} / jour · {c.plan.titres?.length ?? 0} titres ·
          créée {ilYA(c.cree_le)}
          {c.impressions !== null &&
            ` · ${c.impressions} impressions, ${c.clics} clics, ${c.cout?.toFixed(2)} dépensés` +
              (c.conversions !== null ? `, ${c.conversions} conversions` : "")}
        </p>
      )}
    </li>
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
    <section>
      <div className="space-y-4 p-6">
        <p className="text-sm text-doux">{DESCRIPTIONS[c.plateforme]}</p>
        {!c.configure ? (
          <p className="rounded-lg border border-attente/40 bg-attente/5 px-3 py-2 text-sm">
            La connexion {NOMS_COMPTES[c.plateforme]} n'est pas encore disponible. Elle sera activée prochainement.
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

const JOURS: [string, string][] = [
  ["mon", "Lundi"],
  ["tue", "Mardi"],
  ["wed", "Mercredi"],
  ["thu", "Jeudi"],
  ["fri", "Vendredi"],
  ["sat", "Samedi"],
  ["sun", "Dimanche"],
];

type ChampTexte = "a_propos" | "description" | "telephone" | "site" | "email";
const CHAMPS_PAGE: [ChampTexte, string][] = [
  ["a_propos", "À propos (255 caractères au maximum)"],
  ["description", "Description"],
  ["telephone", "Téléphone"],
  ["site", "Site internet"],
  ["email", "E-mail"],
];

/** La Page Facebook elle-même : ce que vous enregistrez ici change aussitôt sur Facebook. */
function EditeurPage() {
  const page = useQuery({ queryKey: ["page-facebook"], queryFn: api.pageFacebook, retry: false });
  if (page.isLoading) return <p className="p-6 text-sm text-doux">Lecture de votre Page…</p>;
  if (page.error) return <p className="p-6 text-sm text-erreur">{page.error.message}</p>;
  return page.data ? <FormulairePage page={page.data} /> : null;
}

function FormulairePage({ page }: { page: PageFacebook }) {
  const client = useQueryClient();
  const [valeurs, setValeurs] = useState<Record<ChampTexte, string>>({
    a_propos: page.a_propos,
    description: page.description,
    telephone: page.telephone,
    site: page.site,
    email: page.email,
  });
  const [horaires, setHoraires] = useState<Record<string, string>>(page.horaires);
  const [couverture, setCouverture] = useState<{ id: string; apercu: string } | null>(null);
  const [enregistre, setEnregistre] = useState(false);
  const envoi = useMutation({
    mutationFn: api.envoyerMedia,
    onSuccess: (m, fichier) => setCouverture({ id: m.id, apercu: URL.createObjectURL(fichier) }),
  });
  const enregistrer = useMutation({
    mutationFn: () => {
      // Seuls les champs modifiés partent vers Facebook.
      const changes = Object.fromEntries(CHAMPS_PAGE.filter(([k]) => valeurs[k] !== page[k]).map(([k]) => [k, valeurs[k]]));
      const horairesChanges = JSON.stringify(horaires) !== JSON.stringify(page.horaires);
      return api.modifierPageFacebook({
        ...changes,
        ...(horairesChanges ? { horaires } : {}),
        ...(couverture ? { couverture_media_id: couverture.id } : {}),
      });
    },
    onSuccess: (nouvelle) => {
      client.setQueryData(["page-facebook"], nouvelle);
      setCouverture(null);
      setEnregistre(true);
    },
  });
  const ouvert = (jour: string) => `${jour}_1_open` in horaires;
  const basculerJour = (jour: string) => {
    const h = { ...horaires };
    if (ouvert(jour)) {
      for (const n of ["1", "2"]) {
        delete h[`${jour}_${n}_open`];
        delete h[`${jour}_${n}_close`];
      }
    } else {
      h[`${jour}_1_open`] = "09:00";
      h[`${jour}_1_close`] = "18:00";
    }
    setHoraires(h);
    setEnregistre(false);
  };
  const changer = (k: ChampTexte, v: string) => {
    setValeurs({ ...valeurs, [k]: v });
    setEnregistre(false);
  };

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        enregistrer.mutate();
      }}
      className="space-y-5 p-6"
    >
      <p className="text-sm text-doux">
        Ce que vous enregistrez ici change aussitôt sur{" "}
        {page.lien ? (
          <a href={page.lien} target="_blank" rel="noreferrer" className="underline">
            {page.nom}
          </a>
        ) : (
          page.nom
        )}
        . L'expert Réseaux sociaux peut aussi vous proposer des changements dans une mission : vous les validez avant
        qu'ils s'appliquent.
      </p>

      <div className="space-y-2">
        <span className="text-[13px] text-doux">Photo de couverture</span>
        <div className="relative aspect-[2.7/1] max-w-[560px] overflow-hidden rounded-lg border border-bordure bg-fond-doux">
          {(couverture?.apercu || page.couverture) && (
            <img src={couverture?.apercu || page.couverture} alt="" className="h-full w-full object-cover" />
          )}
        </div>
        <label className={`${boutonSecondaire} h-8 cursor-pointer text-[13px]`}>
          {envoi.isPending ? "Envoi…" : couverture ? "Choisir une autre photo" : "Changer la photo"}
          <input
            type="file"
            accept="image/*"
            className="sr-only"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) {
                envoi.mutate(f);
                setEnregistre(false);
              }
            }}
          />
        </label>
        {envoi.error && <p className="text-[13px] text-erreur">{envoi.error.message}</p>}
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        {CHAMPS_PAGE.map(([cle, libelle]) => (
          <label key={cle} className={`block space-y-1.5 ${cle === "description" || cle === "a_propos" ? "sm:col-span-2" : ""}`}>
            <span className="text-[13px] text-doux">{libelle}</span>
            {cle === "description" || cle === "a_propos" ? (
              <textarea
                rows={cle === "description" ? 4 : 2}
                maxLength={cle === "a_propos" ? 255 : 5000}
                value={valeurs[cle]}
                onChange={(e) => changer(cle, e.target.value)}
                className={`${champ} h-auto py-2`}
              />
            ) : (
              <input value={valeurs[cle]} onChange={(e) => changer(cle, e.target.value)} className={champ} />
            )}
          </label>
        ))}
      </div>

      <fieldset className="space-y-2">
        <legend className="text-[13px] text-doux">Horaires d'ouverture</legend>
        <div className="divide-y divide-bordure rounded-lg border border-bordure">
          {JOURS.map(([jour, nom]) => (
            <div key={jour} className="flex flex-wrap items-center gap-3 px-3 py-2 text-sm">
              <label className="flex w-32 items-center gap-2">
                <input type="checkbox" checked={ouvert(jour)} onChange={() => basculerJour(jour)} />
                {nom}
              </label>
              {ouvert(jour) ? (
                <span className="flex items-center gap-2">
                  {(["open", "close"] as const).map((moment, i) => (
                    <span key={moment} className="flex items-center gap-2">
                      {i === 1 && <span className="text-doux">à</span>}
                      <input
                        type="time"
                        aria-label={`${nom}, ${moment === "open" ? "ouverture" : "fermeture"}`}
                        value={horaires[`${jour}_1_${moment}`] ?? ""}
                        onChange={(e) => {
                          setHoraires({ ...horaires, [`${jour}_1_${moment}`]: e.target.value });
                          setEnregistre(false);
                        }}
                        className={`${champ} w-28`}
                      />
                    </span>
                  ))}
                  {horaires[`${jour}_2_open`] && (
                    <span className="text-[13px] text-doux">
                      puis {horaires[`${jour}_2_open`]} à {horaires[`${jour}_2_close`]}
                    </span>
                  )}
                </span>
              ) : (
                <span className="text-doux">Fermé</span>
              )}
            </div>
          ))}
        </div>
      </fieldset>

      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" disabled={enregistrer.isPending || envoi.isPending} className={boutonPrincipal}>
          {enregistrer.isPending ? "Enregistrement…" : "Enregistrer sur ma Page"}
        </button>
        {enregistre && <span className="text-sm text-succes">Votre Page est à jour.</span>}
      </div>
      {enregistrer.error && <p className="text-sm text-erreur">{enregistrer.error.message}</p>}
    </form>
  );
}

/** Brevo : la clé API se colle ici (jamais affichée ensuite), puis on choisit l'expéditeur et la liste. */
function ReglagesBrevo() {
  const client = useQueryClient();
  const etat = useQuery({ queryKey: ["brevo"], queryFn: api.brevo });
  const [cle, setCle] = useState("");
  const maj = (b: EtatBrevo) => client.setQueryData(["brevo"], b);
  const connecter = useMutation({ mutationFn: () => api.connecterBrevo(cle.trim()), onSuccess: (b) => (maj(b), setCle("")) });
  const choisir = useMutation({ mutationFn: api.choisirBrevo, onSuccess: maj });
  const deconnecter = useMutation({
    mutationFn: api.deconnecterBrevo,
    onSuccess: () => client.invalidateQueries({ queryKey: ["brevo"] }),
  });
  const b = etat.data;
  if (!b) return <p className="p-6 text-sm text-doux">Chargement…</p>;

  if (!b.connecte) {
    return (
      <form
        onSubmit={(e) => {
          e.preventDefault();
          connecter.mutate();
        }}
        className="space-y-4 p-6"
      >
        <ol className="list-decimal space-y-1 pl-5 text-sm text-doux">
          <li>
            Dans{" "}
            <a href="https://app.brevo.com/settings/keys/api" target="_blank" rel="noreferrer" className="text-accent underline">
              Brevo, Paramètres › SMTP et API › Clés API
            </a>
            , cliquez sur « Générer une nouvelle clé API ».
          </li>
          <li>Collez-la ci-dessous. Elle reste sur le serveur et ne s'affiche plus ensuite.</li>
        </ol>
        <label className="block space-y-1.5">
          <span className="text-[13px] text-doux">Clé API Brevo</span>
          <input
            type="password"
            autoComplete="off"
            value={cle}
            onChange={(e) => setCle(e.target.value)}
            placeholder="xkeysib-…"
            className={champ}
          />
        </label>
        <button type="submit" disabled={cle.trim().length < 20 || connecter.isPending} className={boutonPrincipal}>
          {connecter.isPending ? "Vérification…" : "Connecter Brevo"}
        </button>
        {connecter.error && <p className="text-sm text-erreur">{connecter.error.message}</p>}
      </form>
    );
  }

  const expediteurs = b.options.expediteurs ?? [];
  const listes = b.options.listes ?? [];
  return (
    <div className="space-y-4 p-6">
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-full bg-succes" /> Connecté : {b.compte}
        </span>
        <button
          onClick={() => deconnecter.mutate()}
          disabled={deconnecter.isPending}
          className={`${boutonSecondaire} ml-auto h-8 text-[13px]`}
        >
          Déconnecter
        </button>
      </div>
      {b.erreur && <p className="text-sm text-erreur">{b.erreur}</p>}
      <label className="block space-y-1.5">
        <span className="text-[13px] text-doux">Expéditeur (adresse validée dans Brevo)</span>
        <select
          value={expediteurs.find((e) => `${e.nom} <${e.email}>` === b.expediteur)?.id ?? ""}
          onChange={(e) => e.target.value && choisir.mutate({ expediteur: e.target.value })}
          className={champ}
        >
          <option value="">Choisir un expéditeur</option>
          {expediteurs.map((e) => (
            <option key={e.id} value={e.id}>
              {e.nom} &lt;{e.email}&gt;
            </option>
          ))}
        </select>
      </label>
      <label className="block space-y-1.5">
        <span className="text-[13px] text-doux">Liste de contacts qui reçoit les campagnes</span>
        <select
          value={listes.find((l) => `${l.nom} (${l.abonnes} contacts)` === b.liste)?.id ?? ""}
          onChange={(e) => e.target.value && choisir.mutate({ liste: e.target.value })}
          className={champ}
        >
          <option value="">Choisir une liste</option>
          {listes.map((l) => (
            <option key={l.id} value={l.id}>
              {l.nom} ({l.abonnes} contacts)
            </option>
          ))}
        </select>
      </label>
      {expediteurs.length === 0 && !b.erreur && (
        <p className="text-[13px] text-doux">Aucun expéditeur validé : ajoutez-en un dans Brevo (Expéditeurs et IP).</p>
      )}
      {choisir.error && <p className="text-sm text-erreur">{choisir.error.message}</p>}
      <p className="text-[13px] text-doux">
        Léa (Contenu) rédige vos e-mails ; après votre approbation, le bouton « Envoyer par e-mail » les envoie à cette
        liste, avec un lien de désinscription.
      </p>
    </div>
  );
}
