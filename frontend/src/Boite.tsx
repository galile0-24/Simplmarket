/** Boîte de réception regroupée : commentaires et messages de Facebook, Instagram et LinkedIn.
 * Tout est gardé côté serveur : le client avance dans sa liste « à traiter », 30 éléments à la fois, et rien ne se
 * perd quand un post attire beaucoup de commentaires. L'expert Réseaux sociaux propose une réponse ; le client la
 * relit, la modifie et l'envoie lui-même.
 */
import { useState } from "react";
import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api, type ElementBoite, type Reseau, type StatutBoite } from "./api";
import { boutonPrincipal, boutonSecondaire, ilYA, useJoueurs } from "./ui";

const NOMS: Record<Reseau, string> = { facebook: "Facebook", instagram: "Instagram", linkedin: "LinkedIn", tiktok: "TikTok" };
const ONGLETS: { cle: StatutBoite; libelle: string }[] = [
  { cle: "a_traiter", libelle: "À traiter" },
  { cle: "traite", libelle: "Traités" },
  { cle: "ignore", libelle: "Ignorés" },
];

function useChangerStatut() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ cles, statut }: { cles: string[]; statut: StatutBoite }) => api.statutBoite(cles, statut),
    onSuccess: () => client.invalidateQueries({ queryKey: ["boite"] }),
  });
}

export default function Boite() {
  const client = useQueryClient();
  const [statut, setStatut] = useState<StatutBoite>("a_traiter");
  const [filtre, setFiltre] = useState<Reseau | null>(null);
  const boite = useInfiniteQuery({
    queryKey: ["boite", statut, filtre],
    queryFn: ({ pageParam }) => api.boite(statut, filtre, pageParam),
    initialPageParam: 0,
    getNextPageParam: (derniere, pages) => (derniere.suite ? pages.length : undefined),
    refetchInterval: 60_000,
  });
  const actualiser = useMutation({
    mutationFn: api.actualiserBoite,
    onSettled: () => client.invalidateQueries({ queryKey: ["boite"] }),
  });
  const changer = useChangerStatut();

  const premiere = boite.data?.pages[0];
  const elements = boite.data?.pages.flatMap((p) => p.elements) ?? [];
  const compteurs = premiere?.compteurs;
  const cles = elements.flatMap((e) => (e.cle ? [e.cle] : []));

  return (
    <div className="flex-1 overflow-y-auto bg-fond">
      <div className="mx-auto max-w-3xl space-y-6 px-4 py-8">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-3xl font-semibold tracking-tighter">Messages</h1>
            <p className="mt-1 text-sm text-doux">
              Les commentaires et messages de Facebook, Instagram et LinkedIn, au même endroit. TikTok ne permet pas
              de les lire depuis une autre application : répondez-y dans l'appli TikTok.
            </p>
          </div>
          {!premiere?.exemples && (
            <button onClick={() => actualiser.mutate()} disabled={actualiser.isPending} className={`${boutonSecondaire} h-9 text-[13px]`}>
              {actualiser.isPending ? "Actualisation…" : "Actualiser"}
            </button>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div role="tablist" aria-label="Statut" className="inline-flex rounded-full bg-fond-doux p-1">
            {ONGLETS.map((o) => (
              <button
                key={o.cle}
                role="tab"
                aria-selected={statut === o.cle}
                onClick={() => setStatut(o.cle)}
                className={`flex items-center gap-2 rounded-full px-4 py-1.5 text-[13px] transition-all ${
                  statut === o.cle ? "bg-fond font-medium shadow-sm" : "text-doux hover:text-texte"
                }`}
              >
                {o.libelle}
                {compteurs && (
                  <span
                    className={`rounded-full px-1.5 text-xs tabular-nums ${
                      o.cle === "a_traiter" && compteurs.a_traiter > 0 ? "bg-accent text-white" : "bg-fond-survol text-doux"
                    }`}
                  >
                    {compteurs[o.cle]}
                  </span>
                )}
              </button>
            ))}
          </div>
          <div role="group" aria-label="Filtrer par réseau" className="inline-flex rounded-full border border-bordure bg-fond p-0.5">
            {([null, "facebook", "instagram", "linkedin"] as const).map((f) => (
              <button
                key={f ?? "tous"}
                onClick={() => setFiltre(f)}
                aria-pressed={filtre === f}
                className={`rounded-full px-3 py-1 text-[13px] ${filtre === f ? "bg-fond-survol font-medium" : "text-doux hover:text-texte"}`}
              >
                {f ? NOMS[f] : "Tous"}
              </button>
            ))}
          </div>
        </div>

        {premiere?.exemples && (
          <p className="rounded-xl border border-attente/40 bg-attente/5 px-3 py-2 text-sm">
            Démo gratuite : voici des exemples de messages. Connectez vos comptes dans l'onglet Connecteurs pour voir
            ceux de vos clients.
          </p>
        )}
        {premiere?.quota_atteint && (
          <p role="status" className="rounded-xl border border-attente/40 bg-attente/5 px-3 py-2 text-sm">
            Vous avez reçu un volume inhabituel de messages aujourd'hui. Les nouveaux seront de nouveau enregistrés
            demain ; en attendant, retrouvez-les directement sur vos réseaux.
          </p>
        )}
        {premiere?.erreurs.map((e) => (
          <p key={e} className="text-sm text-erreur">
            {e}
          </p>
        ))}
        {boite.error && <p className="text-sm text-erreur">Les messages n'ont pas pu être chargés. Réessayez dans un instant.</p>}
        {boite.isLoading && <p className="text-sm text-doux">Chargement des messages…</p>}
        {boite.isSuccess && elements.length === 0 && (
          <p className="rounded-2xl border border-bordure bg-fond p-6 text-center text-sm text-doux">
            {statut === "a_traiter"
              ? "Tout est traité. Les nouveaux commentaires et messages apparaîtront ici."
              : statut === "traite"
                ? "Les éléments auxquels vous avez répondu apparaîtront ici."
                : "Les éléments ignorés apparaîtront ici."}
          </p>
        )}

        {statut === "a_traiter" && cles.length > 1 && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-fond-doux px-4 py-2.5 text-[13px]">
            <span className="text-doux">
              {cles.length} affichés{compteurs && compteurs.a_traiter > cles.length ? ` sur ${compteurs.a_traiter}` : ""}
            </span>
            <button
              onClick={() => changer.mutate({ cles, statut: "traite" })}
              disabled={changer.isPending}
              className="rounded-full px-3 py-1 font-medium text-accent hover:bg-accent-doux/60"
            >
              Marquer ces {cles.length} comme traités
            </button>
          </div>
        )}

        <ul className="space-y-3">
          {elements.map((e) => (
            <Element key={e.cle ?? `${e.plateforme}-${e.id}`} e={e} />
          ))}
        </ul>

        {boite.hasNextPage && (
          <button
            onClick={() => boite.fetchNextPage()}
            disabled={boite.isFetchingNextPage}
            className={`${boutonSecondaire} w-full justify-center`}
          >
            {boite.isFetchingNextPage ? "Chargement…" : "Voir plus"}
          </button>
        )}
      </div>
    </div>
  );
}

function Element({ e }: { e: ElementBoite }) {
  const client = useQueryClient();
  const social = useJoueurs().social;
  const changer = useChangerStatut();
  const [reponse, setReponse] = useState("");
  const proposer = useMutation({
    mutationFn: () => api.suggererReponse(e.plateforme, e.texte),
    onSuccess: (r) => setReponse(r.texte),
  });
  const envoyer = useMutation({
    mutationFn: () => api.repondre(e, reponse.trim()),
    onSuccess: () => {
      setReponse("");
      client.invalidateQueries({ queryKey: ["boite"] });
    },
  });
  const statut = (s: StatutBoite) => e.cle && changer.mutate({ cles: [e.cle], statut: s });

  return (
    <li className="entree-page space-y-3 rounded-2xl border border-bordure bg-fond p-4">
      <div className="flex flex-wrap items-center gap-2 text-[13px]">
        <span className="rounded-full border border-bordure px-2 py-0.5 text-xs">{NOMS[e.plateforme]}</span>
        <span className="text-doux">{e.type === "message" ? "Message privé" : "Commentaire"}</span>
        <span className="font-medium">{e.auteur}</span>
        {e.date && <span className="ml-auto text-xs text-doux">{ilYA(e.date)}</span>}
      </div>
      <p className="text-[15px] break-words">{e.texte}</p>
      {e.type === "commentaire" && (e.contexte || e.lien) && (
        <p className="text-xs text-doux">
          {e.contexte && <>Sur votre publication : « {e.contexte} »</>}
          {e.lien && (
            <>
              {e.contexte && " · "}
              <a href={e.lien} target="_blank" rel="noreferrer" className="underline">
                voir
              </a>
            </>
          )}
        </p>
      )}

      {e.statut === "a_traiter" ? (
        <div className="space-y-2">
          <textarea
            rows={2}
            value={reponse}
            onChange={(ev) => setReponse(ev.target.value)}
            aria-label={`Votre réponse à ${e.auteur}`}
            placeholder="Votre réponse"
            className="block w-full resize-none rounded-xl border border-bordure bg-fond-doux px-3 py-2 text-sm outline-none focus:border-bordure-forte"
          />
          <div className="flex flex-wrap items-center gap-2">
            <button onClick={() => proposer.mutate()} disabled={proposer.isPending} className={`${boutonSecondaire} h-8 text-[13px]`}>
              {proposer.isPending ? `${social.nom} rédige…` : `Proposer une réponse (${social.nom})`}
            </button>
            {e.cle && (
              <>
                <button onClick={() => statut("traite")} disabled={changer.isPending} className="h-8 rounded-full px-3 text-[13px] text-doux hover:bg-fond-survol hover:text-texte">
                  Déjà traité
                </button>
                <button onClick={() => statut("ignore")} disabled={changer.isPending} className="h-8 rounded-full px-3 text-[13px] text-doux hover:bg-fond-survol hover:text-texte">
                  Ignorer
                </button>
              </>
            )}
            <button
              onClick={() => reponse.trim() && envoyer.mutate()}
              disabled={!reponse.trim() || envoyer.isPending}
              className={`${boutonPrincipal} h-8 text-[13px] sm:ml-auto`}
            >
              {envoyer.isPending ? "Envoi…" : "Envoyer la réponse"}
            </button>
          </div>
        </div>
      ) : (
        e.cle && (
          <button onClick={() => statut("a_traiter")} disabled={changer.isPending} className="h-8 rounded-full px-3 text-[13px] text-accent hover:bg-accent-doux/60">
            Remettre à traiter
          </button>
        )
      )}
      {(proposer.error || envoyer.error || changer.error) && (
        <p className="text-[13px] text-erreur">{(proposer.error ?? envoyer.error ?? changer.error)?.message}</p>
      )}
    </li>
  );
}
