/** Aperçu des publications : le client voit son contenu tel qu'il apparaîtra une fois posté.
 *
 * Rendus volontairement neutres (sans logo ni charte des plateformes) : ils montrent la mise en page,
 * la coupure « voir plus », les hashtags, la place du visuel et les limites de longueur.
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api, type FichePage, type ModificationPublication, type Plateforme, type Publication } from "./api";
import { boutonPrincipal, boutonSecondaire, useTheme } from "./ui";

const RESEAUX: Record<Plateforme, { nom: string; limite: number; coupure: number; image: "carre" | "large" | "aucune" }> = {
  linkedin: { nom: "LinkedIn", limite: 3000, coupure: 210, image: "large" },
  instagram: { nom: "Instagram", limite: 2200, coupure: 125, image: "carre" },
  facebook: { nom: "Facebook", limite: 63206, coupure: 480, image: "large" },
  x: { nom: "X (Twitter)", limite: 280, coupure: 280, image: "aucune" },
  tiktok: { nom: "TikTok", limite: 2200, coupure: 100, image: "carre" },
};

const LIMITE_TITRE_ADS = 30;
const LIMITE_DESCRIPTION_ADS = 90;

function useMarque() {
  const { profil } = useTheme();
  const nom = profil.nom.trim() || "Votre entreprise";
  const domaine = profil.site.replace(/^https?:\/\//, "").replace(/\/.*$/, "") || "votre-site.fr";
  const initiales = nom
    .split(/\s+/)
    .slice(0, 2)
    .map((m) => m[0]?.toUpperCase())
    .join("");
  return { nom, domaine, initiales };
}

/** Liste des publications d'un livrable, chacune dans son aperçu, modifiable avec le crayon. */
export default function Apercus({
  publications,
  jobId,
  approuve = false,
}: {
  publications: Publication[];
  jobId?: string;
  approuve?: boolean;
}) {
  const [enEdition, setEnEdition] = useState<number | null>(null);
  return (
    <div className="space-y-6">
      {publications.map((p, i) => (
        <div key={i} className="relative">
          {enEdition === i && jobId ? (
            <Edition p={p} jobId={jobId} index={i} onFin={() => setEnEdition(null)} />
          ) : (
            <>
              {jobId && (
                <button
                  onClick={() => setEnEdition(i)}
                  aria-label="Modifier ce contenu"
                  title="Modifier"
                  className="absolute top-0 right-0 z-10 flex h-8 w-8 items-center justify-center rounded-full text-doux transition-colors hover:bg-fond-survol hover:text-texte"
                >
                  <svg aria-hidden viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16v4zM13.5 6.5l4 4" />
                  </svg>
                </button>
              )}
              {p.type === "social" && <PostSocial p={p} />}
              {p.type === "annonce" && <AnnonceGoogle p={p} />}
              {p.type === "email" && <Email p={p} />}
              {p.type === "article" && <Article p={p} />}
              {p.type === "page_facebook" && <ModificationPage p={p} jobId={jobId} index={i} approuve={approuve} />}
            </>
          )}
        </div>
      ))}
      <p className="text-xs text-doux">Aperçu indicatif : l'affichage final dépend de la plateforme et de l'écran.</p>
    </div>
  );
}

function Etiquette({ children }: { children: string }) {
  return <p className="mb-2 text-xs font-medium text-doux">{children}</p>;
}

function Alerte({ children }: { children: string }) {
  return (
    <p role="alert" className="mt-2 rounded-md border border-attente/50 bg-attente/10 px-2.5 py-1.5 text-[13px]">
      {children}
    </p>
  );
}

function Pastille({ initiales }: { initiales: string }) {
  return (
    <span
      aria-hidden
      className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-texte text-sm font-semibold text-inverse"
    >
      {initiales}
    </span>
  );
}

/** Un contenu seul, dans son aperçu (propositions de la semaine). */
export function ApercuPublication({ p, image }: { p: Publication; image?: string }) {
  if (p.type === "social") return <PostSocial p={p} image={image} />;
  if (p.type === "annonce") return <AnnonceGoogle p={p} />;
  if (p.type === "email") return <Email p={p} />;
  if (p.type === "article") return <Article p={p} />;
  return null;
}

function PostSocial({ p, image: photo }: { p: Publication; image?: string }) {
  const { nom, initiales } = useMarque();
  const [deplie, setDeplie] = useState(false);
  const reseau = RESEAUX[p.plateforme ?? "linkedin"];
  const tags = p.hashtags.map((h) => `#${h}`).join(" ");
  const complet = [p.texte, tags].filter(Boolean).join("\n\n");
  const coupe = !deplie && complet.length > reseau.coupure;
  const affiche = coupe ? complet.slice(0, reseau.coupure).trimEnd() : complet;

  const image = reseau.image !== "aucune" && (photo ? (
    <img
      src={photo}
      alt="Photo de la publication"
      className={`w-full object-cover ${reseau.image === "carre" ? "aspect-square" : "aspect-[1.91/1]"}`}
    />
  ) : (
    <div
      className={`flex items-center justify-center bg-fond-survol px-6 text-center text-[13px] text-doux ${
        reseau.image === "carre" ? "aspect-square" : "aspect-[1.91/1]"
      }`}
    >
      {p.visuel ? `Idée de visuel : ${p.visuel}` : "Votre photo ou visuel ici"}
    </div>
  ));

  return (
    <figure aria-label={`Aperçu du post ${reseau.nom}`}>
      <Etiquette>{`Aperçu ${reseau.nom}`}</Etiquette>
      <div className="max-w-[480px] overflow-hidden rounded-xl border border-bordure bg-fond">
        <div className="flex items-center gap-2.5 px-4 pt-3 pb-2">
          <Pastille initiales={initiales} />
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold">{nom}</p>
            <p className="text-xs text-doux">À l'instant</p>
          </div>
        </div>
        {reseau.image === "carre" && image}
        <p className="px-4 py-2 text-[14px] leading-relaxed whitespace-pre-wrap">
          {affiche.split(/(#[\wÀ-ÿ-]+)/g).map((morceau, i) =>
            morceau.startsWith("#") ? (
              <span key={i} className="text-info">
                {morceau}
              </span>
            ) : (
              morceau
            ),
          )}
          {coupe && (
            <>
              …{" "}
              <button onClick={() => setDeplie(true)} className="text-doux underline">
                voir plus
              </button>
            </>
          )}
        </p>
        {reseau.image === "large" && image}
        <div aria-hidden className="flex justify-around border-t border-bordure px-4 py-2 text-xs text-doux">
          <span>J'aime</span>
          <span>Commenter</span>
          <span>Partager</span>
        </div>
      </div>
      {complet.length > reseau.limite && (
        <Alerte>{`Trop long pour ${reseau.nom} : ${complet.length} caractères pour ${reseau.limite} au maximum.`}</Alerte>
      )}
    </figure>
  );
}

function AnnonceGoogle({ p }: { p: Publication }) {
  const { domaine } = useMarque();
  const [debut, setDebut] = useState(0);
  // Google combine jusqu'à 3 titres et 2 descriptions : on fait tourner les combinaisons.
  const titres = [0, 1, 2].map((i) => p.titres[(debut + i) % p.titres.length]).filter((t, i, l) => l.indexOf(t) === i);
  const trop = [
    ...p.titres.filter((t) => t.length > LIMITE_TITRE_ADS).map((t) => `titre « ${t} » (${t.length}/${LIMITE_TITRE_ADS})`),
    ...p.descriptions
      .filter((d) => d.length > LIMITE_DESCRIPTION_ADS)
      .map((d) => `description de ${d.length} caractères (${LIMITE_DESCRIPTION_ADS} maximum)`),
  ];

  return (
    <figure aria-label="Aperçu de l'annonce Google">
      <Etiquette>Aperçu de l'annonce Google</Etiquette>
      <div className="max-w-[600px] rounded-xl border border-bordure bg-fond p-4">
        <p className="text-xs">
          <span className="font-semibold">Sponsorisé</span> <span className="text-doux">· {domaine}</span>
        </p>
        <p className="mt-1 text-lg leading-snug text-info">{titres.join(" | ")}</p>
        <p className="mt-1 text-sm text-doux">{p.descriptions.slice(0, 2).join(" ")}</p>
      </div>
      {p.titres.length > 3 && (
        <button
          onClick={() => setDebut((debut + 1) % p.titres.length)}
          className="mt-2 text-[13px] text-doux underline hover:text-texte"
        >
          Voir une autre combinaison de titres
        </button>
      )}
      {trop.length > 0 && <Alerte>{`Google refusera : ${trop.join(" ; ")}. Raccourcissez avant de publier.`}</Alerte>}
    </figure>
  );
}

function Email({ p }: { p: Publication }) {
  const { nom } = useMarque();
  return (
    <figure aria-label="Aperçu de l'e-mail">
      <Etiquette>Aperçu de l'e-mail</Etiquette>
      <div className="max-w-[640px] overflow-hidden rounded-xl border border-bordure bg-fond">
        <dl className="space-y-1 border-b border-bordure bg-fond-doux px-4 py-3 text-[13px]">
          <div className="flex gap-2">
            <dt className="w-12 shrink-0 text-doux">De</dt>
            <dd>{nom}</dd>
          </div>
          <div className="flex gap-2">
            <dt className="w-12 shrink-0 text-doux">Objet</dt>
            <dd className="font-semibold">{p.titre || "(objet à définir)"}</dd>
          </div>
        </dl>
        <div className="markdown px-5 py-4">
          <Markdown remarkPlugins={[remarkGfm]}>{p.texte}</Markdown>
        </div>
      </div>
    </figure>
  );
}

function Article({ p }: { p: Publication }) {
  const { domaine } = useMarque();
  const lien = (p.titre ?? "article")
    .toLowerCase()
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "")
    .slice(0, 60);
  return (
    <figure aria-label="Aperçu de l'article">
      <Etiquette>Aperçu de l'article sur votre site</Etiquette>
      <div className="max-w-[720px] overflow-hidden rounded-xl border border-bordure bg-fond">
        <p className="truncate border-b border-bordure bg-fond-doux px-4 py-2 font-mono text-xs text-doux">
          {domaine}/blog/{lien}
        </p>
        <article className="px-5 py-5 sm:px-8">
          {p.titre && <h1 className="text-2xl font-semibold tracking-tight">{p.titre}</h1>}
          <div className="markdown mt-4">
            <Markdown remarkPlugins={[remarkGfm]}>{p.texte}</Markdown>
          </div>
        </article>
      </div>
    </figure>
  );
}

const CHAMPS_FICHE: [keyof FichePage, string][] = [
  ["a_propos", "À propos"],
  ["description", "Description"],
  ["telephone", "Téléphone"],
  ["site", "Site internet"],
  ["email", "E-mail"],
];

/** Changements proposés pour la Page Facebook : rien ne change sur la Page avant le clic du client. */
function ModificationPage({ p, jobId, index, approuve }: { p: Publication; jobId?: string; index: number; approuve: boolean }) {
  const client = useQueryClient();
  const appliquer = useMutation({
    mutationFn: () => api.appliquerFiche(jobId!, index),
    onSuccess: (apercu) => client.setQueryData(["apercu", jobId], apercu),
  });
  const lignes = CHAMPS_FICHE.filter(([cle]) => p.fiche?.[cle]);
  return (
    <figure aria-label="Modification de la Page Facebook">
      <Etiquette>Modification de votre Page Facebook</Etiquette>
      <div className="max-w-[560px] overflow-hidden rounded-xl border border-bordure bg-fond">
        <dl className="divide-y divide-bordure">
          {lignes.map(([cle, libelle]) => (
            <div key={cle} className="space-y-0.5 px-4 py-3">
              <dt className="text-xs text-doux">{libelle}</dt>
              <dd className="text-sm whitespace-pre-line">{p.fiche?.[cle]}</dd>
            </div>
          ))}
          {lignes.length === 0 && <p className="px-4 py-3 text-sm text-doux">Aucun changement proposé.</p>}
        </dl>
        <div className="flex flex-wrap items-center gap-3 border-t border-bordure bg-fond-doux px-4 py-3 text-[13px]">
          {p.appliquee_le ? (
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-succes" /> Appliqué à votre Page le{" "}
              {new Date(p.appliquee_le).toLocaleDateString("fr-FR")}
            </span>
          ) : !approuve ? (
            <span className="text-doux">Approuvez le livrable pour appliquer ces changements à votre Page.</span>
          ) : (
            jobId && (
              <button
                onClick={() => appliquer.mutate()}
                disabled={appliquer.isPending || lignes.length === 0}
                className={`${boutonPrincipal} h-8 text-[13px]`}
              >
                {appliquer.isPending ? "Application…" : "Appliquer à ma Page"}
              </button>
            )
          )}
        </div>
      </div>
      {appliquer.error && <p className="mt-2 text-[13px] text-erreur">{appliquer.error.message}</p>}
    </figure>
  );
}

const champ =
  "w-full rounded-xl border border-bordure bg-fond px-3 py-2 text-sm outline-none focus:border-accent focus:ring-2 focus:ring-accent/15";

/** Modification d'un contenu : c'est ce texte qui sera publié.
 * Sans jobId, `enregistrerVia` reçoit les champs (propositions de la semaine). */
export function Edition({
  p,
  jobId,
  index = 0,
  onFin,
  enregistrerVia,
}: {
  p: Publication;
  jobId?: string;
  index?: number;
  onFin: () => void;
  enregistrerVia?: (champs: ModificationPublication) => Promise<unknown>;
}) {
  const client = useQueryClient();
  const [titre, setTitre] = useState(p.titre ?? "");
  const [texte, setTexte] = useState(p.texte);
  const [hashtags, setHashtags] = useState(p.hashtags.map((h) => `#${h}`).join(" "));
  const [titres, setTitres] = useState(p.titres.join("\n"));
  const [descriptions, setDescriptions] = useState(p.descriptions.join("\n"));
  const [fiche, setFiche] = useState<FichePage>(
    p.fiche ?? { a_propos: null, description: null, telephone: null, site: null, email: null },
  );
  const lignes = (v: string) => v.split("\n").map((l) => l.trim()).filter(Boolean);
  const enregistrer = useMutation({
    mutationFn: async () => {
      const champs: ModificationPublication = {
        titre: titre.trim() || null,
        texte,
        hashtags: hashtags.split(/[\s,]+/).map((h) => h.replace(/^#/, "")).filter(Boolean),
        titres: lignes(titres),
        descriptions: lignes(descriptions),
        ...(p.type === "page_facebook" ? { fiche } : {}),
      };
      if (enregistrerVia) return enregistrerVia(champs);
      client.setQueryData(["apercu", jobId], await api.modifierPublication(jobId!, index, champs));
    },
    onSuccess: onFin,
  });
  const libelle = {
    social: "le post",
    annonce: "l'annonce",
    email: "l'e-mail",
    article: "l'article",
    page_facebook: "les changements de la Page",
  }[p.type];
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        enregistrer.mutate();
      }}
      className="fenetre-entree max-w-[720px] space-y-3 rounded-2xl border border-accent/40 bg-fond p-4"
    >
      <p className="text-sm font-medium">Modifier {libelle}</p>
      {(p.type === "article" || p.type === "email") && (
        <label className="block space-y-1 text-[13px]">
          <span className="text-doux">{p.type === "email" ? "Objet" : "Titre"}</span>
          <input value={titre} onChange={(e) => setTitre(e.target.value)} className={champ} />
        </label>
      )}
      {p.type === "page_facebook" ? (
        CHAMPS_FICHE.map(([cle, nom]) => (
          <label key={cle} className="block space-y-1 text-[13px]">
            <span className="text-doux">
              {nom}
              {cle === "a_propos" && " (255 caractères au maximum)"}
            </span>
            {cle === "description" || cle === "a_propos" ? (
              <textarea
                rows={cle === "description" ? 5 : 3}
                maxLength={cle === "a_propos" ? 255 : undefined}
                value={fiche[cle] ?? ""}
                onChange={(e) => setFiche({ ...fiche, [cle]: e.target.value || null })}
                className={champ}
              />
            ) : (
              <input
                value={fiche[cle] ?? ""}
                onChange={(e) => setFiche({ ...fiche, [cle]: e.target.value || null })}
                className={champ}
              />
            )}
          </label>
        ))
      ) : p.type === "annonce" ? (
        <>
          <label className="block space-y-1 text-[13px]">
            <span className="text-doux">Titres, un par ligne (30 caractères au maximum)</span>
            <textarea rows={4} value={titres} onChange={(e) => setTitres(e.target.value)} className={champ} />
          </label>
          <label className="block space-y-1 text-[13px]">
            <span className="text-doux">Descriptions, une par ligne (90 caractères au maximum)</span>
            <textarea rows={3} value={descriptions} onChange={(e) => setDescriptions(e.target.value)} className={champ} />
          </label>
        </>
      ) : (
        <label className="block space-y-1 text-[13px]">
          <span className="text-doux">Texte</span>
          <textarea
            rows={p.type === "social" ? 6 : 14}
            value={texte}
            onChange={(e) => setTexte(e.target.value)}
            className={`${champ} leading-relaxed`}
          />
        </label>
      )}
      {p.type === "social" && (
        <label className="block space-y-1 text-[13px]">
          <span className="text-doux">Hashtags</span>
          <input value={hashtags} onChange={(e) => setHashtags(e.target.value)} placeholder="#boulangerie #lyon" className={champ} />
        </label>
      )}
      <div className="flex flex-wrap gap-2">
        <button type="submit" disabled={enregistrer.isPending} className={`${boutonPrincipal} h-9 text-[13px]`}>
          {enregistrer.isPending ? "Enregistrement…" : "Enregistrer"}
        </button>
        <button type="button" onClick={onFin} className={`${boutonSecondaire} h-9 text-[13px]`}>
          Annuler
        </button>
      </div>
      {enregistrer.error && <p className="text-[13px] text-erreur">{enregistrer.error.message}</p>}
    </form>
  );
}
