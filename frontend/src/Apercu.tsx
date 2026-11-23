/** Aperçu des publications : le client voit son contenu tel qu'il apparaîtra une fois posté.
 *
 * Rendus volontairement neutres (sans logo ni charte des plateformes) : ils montrent la mise en page,
 * la coupure « voir plus », les hashtags, la place du visuel et les limites de longueur.
 */
import { useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { Plateforme, Publication } from "./api";
import { useTheme } from "./ui";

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

/** Liste des publications d'un livrable, chacune dans son aperçu. */
export default function Apercus({ publications }: { publications: Publication[] }) {
  return (
    <div className="space-y-6">
      {publications.map((p, i) => (
        <div key={i}>
          {p.type === "social" && <PostSocial p={p} />}
          {p.type === "annonce" && <AnnonceGoogle p={p} />}
          {p.type === "email" && <Email p={p} />}
          {p.type === "article" && <Article p={p} />}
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

function PostSocial({ p }: { p: Publication }) {
  const { nom, initiales } = useMarque();
  const [deplie, setDeplie] = useState(false);
  const reseau = RESEAUX[p.plateforme ?? "linkedin"];
  const tags = p.hashtags.map((h) => `#${h}`).join(" ");
  const complet = [p.texte, tags].filter(Boolean).join("\n\n");
  const coupe = !deplie && complet.length > reseau.coupure;
  const affiche = coupe ? complet.slice(0, reseau.coupure).trimEnd() : complet;

  const image = reseau.image !== "aucune" && (
    <div
      className={`flex items-center justify-center bg-fond-survol px-6 text-center text-[13px] text-doux ${
        reseau.image === "carre" ? "aspect-square" : "aspect-[1.91/1]"
      }`}
    >
      {p.visuel ? `Idée de visuel : ${p.visuel}` : "Votre photo ou visuel ici"}
    </div>
  );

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
