/** Sous un livrable approuvé : publier les posts sur les réseaux, ou créer la campagne dans chaque régie.
 * Tout part à l'initiative du client ; les campagnes sont créées en pause ou en brouillon.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, urlMedia, type CompteReseau, type Job, type PublicationReseau, type Reseau } from "./api";
import { boutonPrincipal, boutonSecondaire } from "./ui";

const NOMS: Record<Reseau, string> = { facebook: "Facebook", instagram: "Instagram", linkedin: "LinkedIn", tiktok: "TikTok" };
const RESEAUX: Reseau[] = ["facebook", "instagram", "linkedin", "tiktok"];

/** Réseau -> prêt à publier, ou la raison pour laquelle il ne l'est pas. */
function disponibilites(comptes: CompteReseau[] | undefined): Record<Reseau, string | null> {
  const meta = comptes?.find((c) => c.plateforme === "meta");
  const linkedin = comptes?.find((c) => c.plateforme === "linkedin");
  const tiktok = comptes?.find((c) => c.plateforme === "tiktok");
  return {
    facebook: !meta?.connecte ? "Connectez Meta (onglet Connexions)" : !meta.choix.page ? "Choisissez votre Page Facebook" : null,
    instagram: !meta?.connecte
      ? "Connectez Meta (onglet Connexions)"
      : !meta.choix.instagram
        ? "Aucun compte Instagram professionnel lié à la Page"
        : null,
    linkedin: !linkedin?.connecte
      ? "Connectez LinkedIn (onglet Connexions)"
      : !linkedin.choix.organisation
        ? "Choisissez votre page entreprise"
        : null,
    tiktok: !tiktok?.connecte ? "Connectez TikTok (onglet Connexions)" : null,
  };
}

export function PanneauPublier({ job }: { job: Job }) {
  const client = useQueryClient();
  const comptes = useQuery({ queryKey: ["reseaux"], queryFn: api.reseaux });
  const publications = useQuery({
    queryKey: ["publications", job.id],
    queryFn: () => api.publications(job.id),
    refetchInterval: (r) => (r.state.data?.some((p) => p.statut === "programmee") ? 5000 : false),
  });
  const dispo = disponibilites(comptes.data);
  const [choisis, setChoisis] = useState<Reseau[]>([]);
  const [programmer, setProgrammer] = useState(false);
  const [quand, setQuand] = useState("");
  const [image, setImage] = useState("");
  const [mediaChoisi, setMediaChoisi] = useState<string | null>(null);
  const [erreur, setErreur] = useState("");
  const medias = useQuery({ queryKey: ["medias", job.id], queryFn: () => api.mediasDuJob(job.id), staleTime: Infinity });
  const jointes = medias.data ?? [];
  // Par défaut, la première image jointe à la mission.
  const mediaId = mediaChoisi === "aucune" ? null : (mediaChoisi ?? jointes[0]?.id ?? null);
  const publier = useMutation({
    mutationFn: () =>
      api.publier(job.id, choisis, programmer ? new Date(quand).toISOString() : null, mediaId ? null : image.trim() || null, mediaId),
    onSuccess: () => {
      setChoisis([]);
      client.invalidateQueries({ queryKey: ["publications"] });
    },
  });
  const envoyer = () => {
    if (!choisis.length) return setErreur("Choisissez au moins un réseau.");
    const aUneImage = !!mediaId || /^https?:\/\/.+/.test(image.trim());
    if (choisis.includes("instagram") && !aUneImage)
      return setErreur("Instagram demande une photo : choisissez une image ou collez son adresse.");
    if (choisis.includes("tiktok") && !aUneImage)
      return setErreur("TikTok demande une vidéo ou une photo : choisissez une image ou collez son adresse.");
    if (programmer && (!quand || new Date(quand) <= new Date())) return setErreur("Choisissez une date à venir.");
    setErreur("");
    publier.mutate();
  };
  const aucunCompte = RESEAUX.every((r) => dispo[r]);

  return (
    <section aria-labelledby={`publier-${job.id}`} className="space-y-3 rounded-lg border border-bordure p-4">
      <h3 id={`publier-${job.id}`} className="text-sm font-medium">
        Publier sur vos réseaux
      </h3>
      {!job.approuve ? (
        <p className="text-[13px] text-doux">Approuvez le livrable pour pouvoir le publier.</p>
      ) : aucunCompte ? (
        <p className="text-[13px] text-doux">
          Connectez vos comptes Facebook, Instagram, LinkedIn ou TikTok dans l'onglet Connexions pour publier d'ici.
        </p>
      ) : (
        <>
          <fieldset className="flex flex-wrap gap-2">
            <legend className="sr-only">Réseaux</legend>
            {RESEAUX.map((r) => (
              <label
                key={r}
                title={dispo[r] ?? undefined}
                className={`flex items-center gap-2 rounded-md border border-bordure px-2.5 py-1.5 text-[13px] ${
                  dispo[r] ? "opacity-50" : "cursor-pointer hover:border-bordure-forte"
                }`}
              >
                <input
                  type="checkbox"
                  disabled={!!dispo[r]}
                  checked={choisis.includes(r)}
                  onChange={(e) => setChoisis(e.target.checked ? [...choisis, r] : choisis.filter((x) => x !== r))}
                />
                {NOMS[r]}
                {dispo[r] && <span className="sr-only"> : {dispo[r]}</span>}
              </label>
            ))}
          </fieldset>
          {!!jointes.length && (
            <fieldset className="space-y-1.5 text-[13px]">
              <legend className="text-doux">Image à publier</legend>
              <div className="flex flex-wrap items-center gap-2">
                {jointes.map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => setMediaChoisi(m.id)}
                    aria-pressed={mediaId === m.id}
                    aria-label={`Publier ${m.nom}`}
                    className={`rounded-xl p-0.5 ring-2 ${mediaId === m.id ? "ring-accent" : "ring-transparent hover:ring-bordure-forte"}`}
                  >
                    <img src={urlMedia(m.id)} alt={m.nom} className="h-14 w-14 rounded-lg object-cover" />
                  </button>
                ))}
                <button
                  type="button"
                  onClick={() => setMediaChoisi("aucune")}
                  aria-pressed={!mediaId}
                  className={`h-8 rounded-full border px-3 ${!mediaId ? "border-accent text-accent" : "border-bordure text-doux"}`}
                >
                  Sans ces images
                </button>
              </div>
              {!!mediaId && choisis.includes("linkedin") && (
                <p className="text-doux">LinkedIn recevra le texte seul pour l'instant.</p>
              )}
            </fieldset>
          )}
          {!mediaId && (choisis.includes("instagram") || choisis.includes("tiktok")) && (
            <label className="block space-y-1 text-[13px]">
              <span className="text-doux">
                {choisis.includes("tiktok")
                  ? "Photo ou vidéo (adresse d'un fichier en ligne, JPEG ou MP4) : obligatoire pour Instagram et TikTok"
                  : "Photo pour Instagram (adresse d'une image en ligne, JPEG)"}
              </span>
              <input
                value={image}
                onChange={(e) => setImage(e.target.value)}
                placeholder="https://www.votre-site.fr/photos/baguette.jpg"
                className="h-9 w-full rounded-md border border-bordure bg-fond px-3 text-sm outline-none focus:border-bordure-forte"
              />
            </label>
          )}
          <div className="flex flex-wrap items-center gap-3 text-[13px]">
            <label className="flex items-center gap-1.5">
              <input type="radio" checked={!programmer} onChange={() => setProgrammer(false)} /> Tout de suite
            </label>
            <label className="flex items-center gap-1.5">
              <input type="radio" checked={programmer} onChange={() => setProgrammer(true)} /> Programmer
            </label>
            {programmer && (
              <input
                type="datetime-local"
                value={quand}
                onChange={(e) => setQuand(e.target.value)}
                aria-label="Date et heure de publication"
                className="h-8 rounded-md border border-bordure bg-fond px-2"
              />
            )}
            <button onClick={envoyer} disabled={publier.isPending} className={`${boutonPrincipal} h-8 sm:ml-auto`}>
              {publier.isPending ? "Envoi…" : programmer ? "Programmer" : "Publier"}
            </button>
          </div>
          {(erreur || publier.error) && <p className="text-[13px] text-erreur">{erreur || publier.error?.message}</p>}
        </>
      )}
      {!!publications.data?.length && (
        <ul className="divide-y divide-bordure border-t border-bordure pt-1 text-[13px]">
          {publications.data.map((p) => (
            <LignePublication key={p.id} p={p} />
          ))}
        </ul>
      )}
    </section>
  );
}

function LignePublication({ p }: { p: PublicationReseau }) {
  const client = useQueryClient();
  const annuler = useMutation({
    mutationFn: () => api.annulerPublication(p.id),
    onSuccess: () => client.invalidateQueries({ queryKey: ["publications"] }),
  });
  const date = new Date(p.publiee_le ?? p.programmee_le).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
  return (
    <li className="flex flex-wrap items-center gap-2 py-2">
      <span className="font-medium">{NOMS[p.plateforme]}</span>
      {p.statut === "programmee" && (
        <>
          <span className="text-doux">programmé le {date}</span>
          <button onClick={() => annuler.mutate()} disabled={annuler.isPending} className="ml-auto text-doux underline">
            Annuler
          </button>
        </>
      )}
      {p.statut === "publiee" && (
        <>
          <span className="text-succes">✓ publié le {date}</span>
          {p.lien && (
            <a href={p.lien} target="_blank" rel="noreferrer" className="ml-auto underline">
              Voir le post
            </a>
          )}
        </>
      )}
      {p.statut === "envoyee" && (
        <span className="text-succes">✓ envoyé le {date} dans votre appli TikTok : publiez-le depuis l'appli</span>
      )}
      {p.statut === "echec" && <span className="text-erreur">Non publié : {p.erreur}</span>}
      {p.statut === "annulee" && <span className="text-doux">annulé</span>}
    </li>
  );
}

/** Création de la campagne d'un plan approuvé dans Google Ads, Meta Ads ou LinkedIn Ads. */
export function BoutonsRegies({ job }: { job: Job }) {
  const client = useQueryClient();
  const campagnes = useQuery({ queryKey: ["campagnes"], queryFn: api.campagnes });
  const creer = useMutation({
    mutationFn: (regie: "google" | "meta" | "linkedin") =>
      regie === "google" ? api.creerCampagneAds(job.id) : api.creerCampagneReseau(job.id, regie),
    onSuccess: () => client.invalidateQueries({ queryKey: ["campagnes"] }),
  });
  const creees = new Set(campagnes.data?.filter((c) => c.job_id === job.id).map((c) => c.plateforme));
  const regies = [
    ["google", "Google Ads", "en pause"],
    ["meta", "Meta Ads", "en pause"],
    ["linkedin", "LinkedIn Ads", "en brouillon"],
  ] as const;

  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-center gap-2">
        {regies.map(([regie, nom, etat]) =>
          creees.has(regie) ? (
            <span key={regie} className="inline-flex h-8 items-center gap-1.5 text-[13px] text-doux">
              <span className="h-1.5 w-1.5 rounded-full bg-attente" /> {nom} : campagne créée {etat}
            </span>
          ) : (
            <button
              key={regie}
              onClick={() => creer.mutate(regie)}
              disabled={!job.approuve || creer.isPending}
              title={job.approuve ? `Crée la campagne ${etat} : vous l'activez dans ${nom}` : "Approuvez d'abord le livrable"}
              className={`${boutonSecondaire} h-8 px-3 text-[13px]`}
            >
              {creer.isPending && creer.variables === regie ? "Création…" : `Créer dans ${nom}`}
            </button>
          ),
        )}
      </div>
      {creer.error && <p className="text-[13px] text-erreur">{creer.error.message}</p>}
    </div>
  );
}
