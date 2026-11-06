/** Boîte de réception regroupée : commentaires et messages de Facebook, Instagram et LinkedIn.
 * L'expert Réseaux sociaux propose une réponse ; le client la relit, la modifie et l'envoie lui-même.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type ElementBoite, type Reseau } from "./api";
import { boutonPrincipal, boutonSecondaire, ilYA, useJoueurs } from "./ui";

const NOMS: Record<Reseau, string> = { facebook: "Facebook", instagram: "Instagram", linkedin: "LinkedIn", tiktok: "TikTok" };

export default function Boite() {
  const boite = useQuery({ queryKey: ["boite"], queryFn: api.boite, refetchInterval: 60_000 });
  const [filtre, setFiltre] = useState<Reseau | "tous">("tous");
  const elements = boite.data?.elements.filter((e) => filtre === "tous" || e.plateforme === filtre) ?? [];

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
          <div role="group" aria-label="Filtrer par réseau" className="inline-flex rounded-lg border border-bordure bg-fond p-0.5">
            {(["tous", "facebook", "instagram", "linkedin"] as const).map((f) => (
              <button
                key={f}
                onClick={() => setFiltre(f)}
                aria-pressed={filtre === f}
                className={`rounded-md px-3 py-1 text-[13px] ${filtre === f ? "bg-fond-survol font-medium" : "text-doux hover:text-texte"}`}
              >
                {f === "tous" ? "Tous" : NOMS[f]}
              </button>
            ))}
          </div>
        </div>

        {boite.data?.exemples && (
          <p className="rounded-lg border border-attente/40 bg-attente/5 px-3 py-2 text-sm">
            Démo gratuite : voici des exemples de messages. Connectez vos comptes dans l'onglet Connexions pour voir
            ceux de vos clients.
          </p>
        )}
        {boite.data?.erreurs.map((e) => (
          <p key={e} className="text-sm text-erreur">
            {e}
          </p>
        ))}
        {boite.error && <p className="text-sm text-erreur">Les messages n'ont pas pu être chargés. Réessayez dans un instant.</p>}
        {boite.isLoading && <p className="text-sm text-doux">Chargement des messages…</p>}
        {boite.data && !boite.data.exemples && boite.data.elements.length === 0 && (
          <p className="rounded-lg border border-bordure bg-fond p-6 text-center text-sm text-doux">
            Aucun nouveau commentaire ni message. Ils apparaîtront ici dès que vos clients vous écriront.
          </p>
        )}
        <ul className="space-y-3">
          {elements.map((e) => (
            <Element key={`${e.plateforme}-${e.id}`} e={e} />
          ))}
        </ul>
      </div>
    </div>
  );
}

function Element({ e }: { e: ElementBoite }) {
  const client = useQueryClient();
  const social = useJoueurs().social;
  const [reponse, setReponse] = useState("");
  const [envoyee, setEnvoyee] = useState(false);
  const proposer = useMutation({
    mutationFn: () => api.suggererReponse(e.plateforme, e.texte),
    onSuccess: (r) => setReponse(r.texte),
  });
  const envoyer = useMutation({
    mutationFn: () => api.repondre(e, reponse.trim()),
    onSuccess: () => {
      setEnvoyee(true);
      setReponse("");
      client.invalidateQueries({ queryKey: ["boite"] });
    },
  });

  return (
    <li className="space-y-3 rounded-lg border border-bordure bg-fond p-4">
      <div className="flex flex-wrap items-center gap-2 text-[13px]">
        <span className="rounded border border-bordure px-1.5 py-0.5 text-xs">{NOMS[e.plateforme]}</span>
        <span className="text-doux">{e.type === "message" ? "Message privé" : "Commentaire"}</span>
        <span className="font-medium">{e.auteur}</span>
        {e.date && <span className="ml-auto text-xs text-doux">{ilYA(e.date)}</span>}
      </div>
      <p className="text-[15px]">{e.texte}</p>
      {e.type === "commentaire" && e.contexte && (
        <p className="text-xs text-doux">
          Sur votre publication : « {e.contexte} »
          {e.lien && (
            <>
              {" "}
              ·{" "}
              <a href={e.lien} target="_blank" rel="noreferrer" className="underline">
                voir
              </a>
            </>
          )}
        </p>
      )}
      <div className="space-y-2">
        <textarea
          rows={2}
          value={reponse}
          onChange={(ev) => setReponse(ev.target.value)}
          aria-label={`Votre réponse à ${e.auteur}`}
          placeholder="Votre réponse"
          className="block w-full resize-none rounded-lg border border-bordure bg-fond-doux px-3 py-2 text-sm outline-none focus:border-bordure-forte"
        />
        <div className="flex flex-wrap items-center gap-2">
          <button onClick={() => proposer.mutate()} disabled={proposer.isPending} className={`${boutonSecondaire} h-8 text-[13px]`}>
            {proposer.isPending ? `${social.nom} rédige…` : `Proposer une réponse (${social.nom})`}
          </button>
          <button
            onClick={() => reponse.trim() && envoyer.mutate()}
            disabled={!reponse.trim() || envoyer.isPending}
            className={`${boutonPrincipal} h-8 text-[13px] sm:ml-auto`}
          >
            {envoyer.isPending ? "Envoi…" : "Envoyer la réponse"}
          </button>
        </div>
        {envoyee && <p className="text-[13px] text-succes">Réponse envoyée.</p>}
        {(proposer.error || envoyer.error) && (
          <p className="text-[13px] text-erreur">{(proposer.error ?? envoyer.error)?.message}</p>
        )}
      </div>
    </li>
  );
}
