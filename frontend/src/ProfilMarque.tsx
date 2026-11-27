import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Detection, type Marque, type Theme } from "./api";
import { InfosFacturation } from "./Facturation";
import { boutonPrincipal, boutonSecondaire, useTheme } from "./ui";

const CHAMPS: { cle: Exclude<keyof Marque, "presentation">; libelle: string; aide: string; long?: boolean }[] = [
  { cle: "nom", libelle: "Nom de votre entreprise", aide: "Boulangerie Dupont" },
  { cle: "site", libelle: "Site web", aide: "https://www.boulangerie-dupont.fr" },
  { cle: "secteur", libelle: "Votre activité", aide: "Boulangerie artisanale" },
  { cle: "description", libelle: "Ce que vous proposez", aide: "Ce que vous vendez, à qui, et ce qui vous rend différent", long: true },
  { cle: "cible", libelle: "Vos clients", aide: "Familles et salariés du quartier" },
  { cle: "ton", libelle: "Votre façon de parler", aide: "Chaleureuse, simple, on vouvoie" },
  { cle: "concurrents", libelle: "Vos concurrents", aide: "Boulangerie Martin, Maison Paul" },
];

const VIDE: Marque = { nom: "", site: "", secteur: "", description: "", cible: "", ton: "", concurrents: "", presentation: {} };

// Présentation facultative : le client remplit ce qu'il veut, les agents s'en servent pour lui ressembler.
const RUBRIQUES: { cle: string; libelle: string; aide: string }[] = [
  { cle: "histoire", libelle: "Votre histoire et vos valeurs", aide: "Fondée en 1998 par Marie, trois générations de boulangers, farines locales…" },
  { cle: "offres", libelle: "Vos produits ou services phares", aide: "Baguette de tradition, viennoiseries pur beurre, gâteaux sur commande…" },
  { cle: "zone", libelle: "Où et quand vous trouver", aide: "Lyon 3e, ouvert du mardi au dimanche, 7 h – 19 h 30, livraison au bureau" },
  { cle: "atouts", libelle: "Vos points forts et chiffres clés", aide: "Meilleure baguette du Rhône 2024, 400 clients par jour, 4,8 ★ sur Google" },
  { cle: "a_eviter", libelle: "Ce qu'il faut éviter dans vos contenus", aide: "Pas de promotions agressives, pas de tutoiement, ne pas parler de prix" },
];
const champ =
  "w-full rounded-md border border-bordure bg-fond px-3 py-2 text-sm outline-none transition-colors placeholder:text-doux/70 focus:border-accent focus:ring-2 focus:ring-accent/15";

export default function ProfilMarque() {
  const marque = useQuery({ queryKey: ["marque"], queryFn: api.marque });
  const [valeurs, setValeurs] = useState<Marque>(VIDE);
  useEffect(() => {
    if (marque.data) setValeurs(marque.data);
  }, [marque.data]);
  const client = useQueryClient();
  const enregistrer = useMutation({
    mutationFn: () => api.enregistrerMarque(valeurs),
    onSuccess: (profil) => client.setQueryData(["marque"], profil),
  });

  return (
    <div className="flex-1 overflow-y-auto bg-fond">
      <div className="mx-auto max-w-3xl px-4 py-10">
        <h1 className="text-3xl font-semibold tracking-tighter">Votre entreprise</h1>
        <p className="mt-2 text-doux">Ce que l'équipe sait de vous pour écrire à votre façon, et comment elle se présente.</p>

        <AnalyseSite />
        <ChoixPresentation />

        <form
          className="mt-8 overflow-hidden rounded-lg border border-bordure bg-fond"
          onSubmit={(e) => {
            e.preventDefault();
            enregistrer.mutate();
          }}
        >
          <div className="space-y-5 p-6">
            <div>
              <h2 className="text-lg font-semibold tracking-tight">Identité</h2>
              <p className="mt-1 text-sm text-doux">
                Chaque livrable est écrit pour cette marque, dans son ton, face à ses concurrents.
              </p>
            </div>
            <div className="grid gap-5 sm:grid-cols-2">
              {CHAMPS.map((c) => (
                <label key={c.cle} className={`block space-y-1.5 ${c.long ? "sm:col-span-2" : ""}`}>
                  <span className="text-[13px] text-doux">{c.libelle}</span>
                  {c.long ? (
                    <textarea
                      rows={4}
                      value={valeurs[c.cle]}
                      placeholder={c.aide}
                      onChange={(e) => setValeurs({ ...valeurs, [c.cle]: e.target.value })}
                      className={champ}
                    />
                  ) : (
                    <input
                      value={valeurs[c.cle]}
                      placeholder={c.aide}
                      onChange={(e) => setValeurs({ ...valeurs, [c.cle]: e.target.value })}
                      className={champ}
                    />
                  )}
                </label>
              ))}
            </div>
          </div>
          <Presentation
            valeurs={valeurs.presentation ?? {}}
            changer={(cle, texte) => setValeurs({ ...valeurs, presentation: { ...valeurs.presentation, [cle]: texte } })}
          />
          <div className="flex items-center gap-3 border-t border-bordure bg-fond-doux px-6 py-3">
            <p className="text-sm text-doux">
              {enregistrer.isSuccess
                ? "Profil enregistré."
                : enregistrer.error
                  ? enregistrer.error.message
                  : "S'applique aux prochaines demandes."}
            </p>
            <button type="submit" disabled={enregistrer.isPending} className={`${boutonPrincipal} ml-auto`}>
              Enregistrer
            </button>
          </div>
        </form>

        <div className="mt-6">
          <InfosFacturation />
        </div>
      </div>
    </div>
  );
}

function Presentation({ valeurs, changer }: { valeurs: Record<string, string>; changer: (cle: string, texte: string) => void }) {
  const remplies = RUBRIQUES.filter((r) => valeurs[r.cle]?.trim()).length;
  return (
    <details open={remplies > 0 || undefined} className="group border-t border-bordure">
      <summary className="flex cursor-pointer list-none items-start gap-3 px-6 py-5 marker:hidden">
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-2">
            <span className="text-lg font-semibold tracking-tight">Présentez votre entreprise</span>
            <span className="rounded-full bg-accent-doux px-2 py-0.5 text-xs font-medium text-accent">Facultatif</span>
          </span>
          <span className="mt-1 block text-sm text-doux">
            Plus l'équipe vous connaît, plus ses contenus vous ressemblent. Remplissez seulement ce que vous voulez.
            {remplies > 0 && ` ${remplies} rubrique${remplies > 1 ? "s" : ""} sur ${RUBRIQUES.length} remplie${remplies > 1 ? "s" : ""}.`}
          </span>
        </span>
        <span aria-hidden className="mt-1 text-doux transition-transform group-open:rotate-180">
          ▾
        </span>
      </summary>
      <div className="space-y-5 px-6 pb-6">
        {RUBRIQUES.map((r) => (
          <label key={r.cle} className="block space-y-1.5">
            <span className="text-[13px] text-doux">{r.libelle}</span>
            <textarea
              rows={2}
              maxLength={2000}
              value={valeurs[r.cle] ?? ""}
              placeholder={r.aide}
              onChange={(e) => changer(r.cle, e.target.value)}
              className={champ}
            />
          </label>
        ))}
      </div>
    </details>
  );
}

const CHAMPS_LISIBLES: Record<string, string> = {
  site: "le site",
  nom: "le nom",
  cible: "vos clients",
  ton: "votre façon de parler",
  secteur: "votre activité",
};

/** Lit le site du client pour adapter la présentation et proposer des missions. */
function AnalyseSite() {
  const client = useQueryClient();
  const { profil, catalogue } = useTheme();
  const [url, setUrl] = useState(profil.site);
  const analyse = useMutation({
    mutationFn: (remplacer: boolean) => api.detecterTheme(url, remplacer),
    onSuccess: (resultat) => {
      if (!resultat.confirmation_requise) client.invalidateQueries({ queryKey: ["marque"] });
    },
  });
  const r: Detection | undefined = analyse.data;
  const suggestion = r?.suggested_theme_id && catalogue.themes.find((t) => t.id === r.suggested_theme_id);

  return (
    <section className="mt-8 space-y-3 rounded-lg border border-bordure bg-fond p-6">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">Votre site</h2>
        <p className="mt-1 text-sm text-doux">
          Nous lisons votre site pour comprendre votre activité, choisir la présentation de l'équipe et vous proposer
          des missions utiles. Pour votre site, rien de ce que vous avez rempli n'est remplacé ; pour un autre site,
          nous vous demandons d'abord.
        </p>
      </div>
      <form
        className="flex flex-col gap-2 sm:flex-row"
        onSubmit={(e) => {
          e.preventDefault();
          if (url.trim().length >= 4) analyse.mutate(false);
        }}
      >
        <input
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          aria-label="Adresse de votre site"
          placeholder="www.votre-entreprise.fr"
          className={champ}
        />
        <button type="submit" disabled={analyse.isPending} className={`${boutonSecondaire} shrink-0`}>
          {analyse.isPending ? "Lecture du site…" : "Analyser mon site"}
        </button>
      </form>
      {analyse.error && (
        <p className="text-sm text-erreur">L'analyse n'a pas pu être lancée. Vérifiez votre connexion et réessayez.</p>
      )}
      {r?.confirmation_requise && (
        <div role="alertdialog" aria-labelledby="remplacer-titre" className="space-y-3 rounded-lg border border-attente/50 bg-attente/5 p-4 text-sm">
          <p id="remplacer-titre" className="font-medium">{r.message}</p>
          <p className="text-doux">
            Votre profil actuel : <span className="font-medium text-texte">{r.site_actuel}</span>. En remplaçant, le nom,
            l'activité, les clients, le ton, la présentation, le logo et la couleur seront repris de ce nouveau site.
          </p>
          <p className="text-doux">
            S'il s'agit d'une autre entreprise, créez-lui plutôt son propre compte : ses données resteront séparées.
          </p>
          <div className="flex flex-wrap gap-2">
            <button onClick={() => analyse.mutate(true)} disabled={analyse.isPending} className={boutonPrincipal}>
              {analyse.isPending ? "Lecture du site…" : "Remplacer le profil"}
            </button>
            <button
              onClick={() => {
                analyse.reset();
                setUrl(profil.site);
              }}
              className={boutonSecondaire}
            >
              Annuler
            </button>
          </div>
        </div>
      )}
      {r && !r.confirmation_requise && (
        <div
          role="status"
          className={`space-y-1 rounded-lg border px-3 py-2 text-sm ${
            r.ok ? "border-succes/40 bg-succes/5" : "border-attente/40 bg-attente/5"
          }`}
        >
          <p>{r.message}</p>
          {r.champs_remplis.length > 0 && (
            <p className="text-doux">Nous avons complété {r.champs_remplis.map((c) => CHAMPS_LISIBLES[c] ?? c).join(", ")}.</p>
          )}
          {suggestion && <p className="text-doux">Vous pouvez choisir « {suggestion.label} » juste en dessous.</p>}
        </div>
      )}
    </section>
  );
}

/** Le choix de la présentation de l'équipe : seul l'habillage change, jamais le travail des experts. */
function ChoixPresentation() {
  const client = useQueryClient();
  const { profil, catalogue } = useTheme();
  const choisir = useMutation({
    mutationFn: api.choisirTheme,
    onSuccess: (p) => client.setQueryData(["marque"], p),
  });
  return (
    <section className="mt-6 space-y-3 rounded-lg border border-bordure bg-fond p-6">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">Présentation de l'équipe</h2>
        <p className="mt-1 text-sm text-doux">
          Les mêmes experts font le même travail : seuls leurs noms et leur univers changent.
        </p>
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        {/* Le thème neutre, référence pour tous, en premier. */}
        {[...catalogue.themes]
          .sort((a, b) => Number(b.id === catalogue.defaut) - Number(a.id === catalogue.defaut))
          .map((t) => {
          const actuel = t.id === profil.theme_id;
          return (
            <div key={t.id} className={`flex flex-col gap-3 rounded-lg border p-4 ${actuel ? "border-accent bg-accent-doux/40" : "border-bordure"}`}>
              <div className="flex items-center gap-1.5">
                {(["content", "seo", "ads", "social"] as const).map((r) => (
                  <Pastille key={r} theme={t} role={r} />
                ))}
              </div>
              <div>
                <p className="font-medium">{t.label}</p>
                <p className="mt-1 text-[13px] text-doux">{t.description}</p>
              </div>
              {actuel ? (
                <p className="mt-auto flex h-9 items-center justify-center gap-1.5 text-sm font-medium">
                  <span aria-hidden>✓</span> Présentation actuelle
                </p>
              ) : (
                <button
                  onClick={() => choisir.mutate(t.id)}
                  disabled={choisir.isPending}
                  className={`${boutonSecondaire} mt-auto`}
                >
                  Choisir « {t.label} »
                </button>
              )}
            </div>
          );
        })}
      </div>
      {choisir.error && <p className="text-sm text-erreur">Ce choix n'a pas pu être enregistré. Réessayez.</p>}
    </section>
  );
}

function Pastille({ theme, role }: { theme: Theme; role: keyof Theme["roles"] }) {
  const a = theme.roles[role].avatar;
  return (
    <span
      role="img"
      aria-label={a.alt}
      className="inline-flex h-7 w-7 items-center justify-center rounded-full text-[10px] font-bold ring-1 ring-black/10"
      style={{ background: a.couleur, color: a.encre }}
    >
      {a.symbole}
    </span>
  );
}
