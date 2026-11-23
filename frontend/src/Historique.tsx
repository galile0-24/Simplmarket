/** Tableau de bord > Historique des publications : tout ce qui est parti, prévu, refusé ou annulé. */
import { useState } from "react";
import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api, urlMedia, type PublicationReseau, type Reseau, type StatutHistorique } from "./api";
import { boutonSecondaire } from "./ui";

const NOMS: Record<Reseau, string> = { facebook: "Facebook", instagram: "Instagram", linkedin: "LinkedIn", tiktok: "TikTok" };
const FILTRES: { cle: StatutHistorique | null; libelle: string }[] = [
  { cle: null, libelle: "Toutes" },
  { cle: "publiee", libelle: "Publiées" },
  { cle: "programmee", libelle: "Programmées" },
  { cle: "echec", libelle: "En échec" },
  { cle: "annulee", libelle: "Annulées" },
];
const ETATS: Record<PublicationReseau["statut"], { libelle: string; point: string }> = {
  publiee: { libelle: "Publiée", point: "bg-succes" },
  envoyee: { libelle: "Brouillon dans TikTok", point: "bg-succes" },
  programmee: { libelle: "Programmée", point: "bg-attente" },
  echec: { libelle: "Échec", point: "bg-erreur" },
  annulee: { libelle: "Annulée", point: "bg-bordure-forte" },
};

const imageDe = (url: string) => (url.startsWith("media:") ? urlMedia(url.slice(6)) : url);

export default function Historique() {
  const [statut, setStatut] = useState<StatutHistorique | null>(null);
  const [reseau, setReseau] = useState<Reseau | null>(null);
  const historique = useInfiniteQuery({
    queryKey: ["publications", "historique", statut, reseau],
    queryFn: ({ pageParam }) => api.historiquePublications(statut, reseau, pageParam),
    initialPageParam: 0,
    getNextPageParam: (derniere, pages) => (derniere.suite ? pages.length : undefined),
    refetchInterval: (r) => (r.state.data?.pages.some((p) => p.compteurs.programmee > 0) ? 15_000 : false),
  });
  const compteurs = historique.data?.pages[0]?.compteurs;
  const total = compteurs ? Object.values(compteurs).reduce((a, b) => a + b, 0) : 0;
  const elements = historique.data?.pages.flatMap((p) => p.elements) ?? [];

  return (
    <section aria-label="Historique des publications" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div role="group" aria-label="Filtrer par état" className="inline-flex max-w-full overflow-x-auto rounded-full bg-fond-doux p-1">
          {FILTRES.map((f) => (
            <button
              key={f.libelle}
              onClick={() => setStatut(f.cle)}
              aria-pressed={statut === f.cle}
              className={`flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1 text-[13px] transition-all ${
                statut === f.cle ? "bg-fond font-medium shadow-sm" : "text-doux hover:text-texte"
              }`}
            >
              {f.libelle}
              {compteurs && <span className="text-xs text-doux tabular-nums">{f.cle ? compteurs[f.cle] : total}</span>}
            </button>
          ))}
        </div>
        <label className="text-[13px]">
          <span className="sr-only">Réseau</span>
          <select
            value={reseau ?? ""}
            onChange={(e) => setReseau((e.target.value || null) as Reseau | null)}
            className="h-8 rounded-full border border-bordure bg-fond px-3 outline-none"
          >
            <option value="">Tous les réseaux</option>
            {(Object.keys(NOMS) as Reseau[]).map((r) => (
              <option key={r} value={r}>{NOMS[r]}</option>
            ))}
          </select>
        </label>
      </div>

      {historique.error && <p className="text-sm text-erreur">L'historique n'a pas pu être chargé. Réessayez dans un instant.</p>}
      {historique.isLoading && <p className="text-sm text-doux">Chargement…</p>}
      {historique.isSuccess && !elements.length && (
        <p className="rounded-2xl border border-bordure p-8 text-center text-sm text-doux">
          {total
            ? "Aucune publication ne correspond à ce filtre."
            : "Aucune publication pour l'instant. Approuvez un post de votre expert Réseaux sociaux pour le publier."}
        </p>
      )}

      <ul className="space-y-3">
        {elements.map((p) => (
          <Ligne key={p.id} p={p} />
        ))}
      </ul>

      {historique.hasNextPage && (
        <button
          onClick={() => historique.fetchNextPage()}
          disabled={historique.isFetchingNextPage}
          className={`${boutonSecondaire} w-full justify-center`}
        >
          {historique.isFetchingNextPage ? "Chargement…" : "Voir plus"}
        </button>
      )}
    </section>
  );
}

function Ligne({ p }: { p: PublicationReseau }) {
  const client = useQueryClient();
  const annuler = useMutation({
    mutationFn: () => api.annulerPublication(p.id),
    onSuccess: () => client.invalidateQueries({ queryKey: ["publications"] }),
  });
  const etat = ETATS[p.statut];
  const date = new Date(p.publiee_le ?? p.programmee_le).toLocaleString("fr-FR", { dateStyle: "medium", timeStyle: "short" });
  return (
    <li className="flex gap-4 rounded-2xl border border-bordure bg-fond p-4">
      {p.image_url && (
        <img src={imageDe(p.image_url)} alt="" loading="lazy" className="h-20 w-20 shrink-0 rounded-xl bg-fond-doux object-cover" />
      )}
      <div className="min-w-0 flex-1 space-y-1.5">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px]">
          <span className="font-medium">{NOMS[p.plateforme]}</span>
          <span className="inline-flex items-center gap-1.5">
            <span className={`h-2 w-2 rounded-full ${etat.point}`} />
            {etat.libelle}
          </span>
          <span className="text-doux">{date}</span>
          <span className="ml-auto flex items-center gap-3">
            {p.lien && (
              <a href={p.lien} target="_blank" rel="noreferrer" className="text-accent underline">
                Voir le post
              </a>
            )}
            {p.statut === "programmee" && (
              <button onClick={() => annuler.mutate()} disabled={annuler.isPending} className="text-doux underline hover:text-texte">
                Annuler
              </button>
            )}
          </span>
        </div>
        <p className="line-clamp-3 text-sm break-words whitespace-pre-wrap">{p.texte}</p>
        {p.statut === "echec" && p.erreur && <p className="text-[13px] text-erreur">{p.erreur}</p>}
        {annuler.error && <p className="text-[13px] text-erreur">{annuler.error.message}</p>}
      </div>
    </li>
  );
}
