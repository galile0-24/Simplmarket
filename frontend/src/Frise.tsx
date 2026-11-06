/** Frise des actions : une bulle par jour d'activité, à ouvrir pour lire ce qui a été fait ce jour-là.
 *
 * Chaque jour de la période a sa place sur l'axe (les jours calmes laissent un vide) ; la taille de la bulle
 * suit le nombre d'actions. Les bulles sont des boutons : clavier, lecteur d'écran et mobile compris.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type Evenement } from "./api";
import { METIERS, useJoueurs, type Role } from "./ui";

const RESEAUX: Record<string, string> = {
  facebook: "Facebook",
  instagram: "Instagram",
  linkedin: "LinkedIn",
  tiktok: "TikTok",
  meta: "Meta",
  google: "Google",
};
const REGIES: Record<string, string> = { google: "Google Ads", meta: "Meta Ads", linkedin: "LinkedIn Ads" };

// Familles d'actions, pour le résumé d'une journée et la pastille de chaque ligne.
const FAMILLES: Record<Evenement["type"], { un: string; plusieurs: string; point: string }> = {
  mission_confiee: { un: "mission confiée", plusieurs: "missions confiées", point: "bg-bordure-forte" },
  livrable_pret: { un: "livrable prêt", plusieurs: "livrables prêts", point: "bg-succes" },
  livrable_approuve: { un: "livrable approuvé", plusieurs: "livrables approuvés", point: "bg-succes" },
  mission_echec: { un: "mission en échec", plusieurs: "missions en échec", point: "bg-erreur" },
  publication_programmee: { un: "publication programmée", plusieurs: "publications programmées", point: "bg-attente" },
  publication_publiee: { un: "publication en ligne", plusieurs: "publications en ligne", point: "bg-info" },
  publication_envoyee: { un: "brouillon envoyé", plusieurs: "brouillons envoyés", point: "bg-info" },
  publication_echec: { un: "publication en échec", plusieurs: "publications en échec", point: "bg-erreur" },
  campagne_creee: { un: "campagne créée", plusieurs: "campagnes créées", point: "bg-attente" },
  compte_connecte: { un: "compte connecté", plusieurs: "comptes connectés", point: "bg-bordure-forte" },
};

const cleJour = (d: Date) => `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
const heure = (iso: string) => new Date(iso).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
const dateLongue = (d: Date) => d.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" });

const actions = (n: number) => `${n} action${n > 1 ? "s" : ""}`;

export default function Frise({ jours }: { jours: number }) {
  const historique = useQuery({ queryKey: ["historique", jours], queryFn: () => api.historique(jours), refetchInterval: 30000 });
  const axe = useRef<HTMLDivElement>(null);

  const journees = useMemo(() => {
    const parJour = new Map<string, Evenement[]>();
    for (const e of historique.data ?? []) {
      const cle = cleJour(new Date(e.date));
      parJour.set(cle, [...(parJour.get(cle) ?? []), e]);
    }
    const aujourdhui = new Date();
    return Array.from({ length: jours }, (_, i) => {
      const date = new Date(aujourdhui);
      date.setDate(aujourdhui.getDate() - (jours - 1 - i));
      return { date, evenements: parJour.get(cleJour(date)) ?? [] };
    });
  }, [historique.data, jours]);

  const actives = journees.filter((j) => j.evenements.length);
  const [ouverte, setOuverte] = useState<string | null>(null);
  // Par défaut, la journée active la plus récente est ouverte.
  const choisie = ouverte ?? (actives.length ? cleJour(actives[actives.length - 1].date) : null);
  const journee = journees.find((j) => cleJour(j.date) === choisie);
  const max = Math.max(1, ...actives.map((j) => j.evenements.length));

  useEffect(() => {
    // La frise s'ouvre sur les jours les plus récents (à droite).
    axe.current?.scrollTo({ left: axe.current.scrollWidth });
  }, [jours, historique.isSuccess]);

  return (
    <section aria-labelledby="titre-frise" className="space-y-4">
      <div>
        <h2 id="titre-frise" className="text-lg font-semibold tracking-tight">
          Vue d'ensemble : ce qui a été fait
        </h2>
        <p className="text-sm text-doux">
          Une bulle par jour d'activité, plus grosse quand il s'est passé plus de choses. Touchez une bulle pour
          l'ouvrir.
        </p>
      </div>
      {historique.error && <p className="text-sm text-erreur">La frise n'a pas pu être chargée. Réessayez dans un instant.</p>}
      {historique.isSuccess && actives.length === 0 ? (
        <p className="rounded-lg border border-bordure bg-fond p-6 text-center text-sm text-doux">
          Aucune action sur cette période : confiez une première mission depuis l'accueil.
        </p>
      ) : (
        <div className="rounded-lg border border-bordure bg-fond">
          <div ref={axe} className="overflow-x-auto px-4 pt-6 pb-3">
            <ol aria-label="Jours de la période" className="relative flex w-full min-w-max items-center">
              <span aria-hidden className="absolute inset-x-0 top-[22px] h-px bg-bordure" />
              {journees.map((j, i) => {
                const n = j.evenements.length;
                const cle = cleJour(j.date);
                const taille = n ? 18 + Math.round((n / max) * 22) : 0;
                const etiquette = n > 0 || i === 0 || i === journees.length - 1 || j.date.getDay() === 1;
                return (
                  <li key={cle} className="relative flex min-w-11 flex-1 flex-col items-center">
                    <div className="flex h-11 items-center justify-center">
                      {n ? (
                        <button
                          onClick={() => setOuverte(cle)}
                          aria-expanded={choisie === cle}
                          aria-controls="frise-detail"
                          aria-label={`${dateLongue(j.date)} : ${actions(n)}`}
                          style={{ width: taille, height: taille }}
                          className={`relative z-10 flex items-center justify-center rounded-full text-[11px] font-semibold tabular-nums transition-transform hover:scale-110 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${
                            choisie === cle ? "bg-accent text-white" : "border border-bordure-forte bg-fond-survol text-texte"
                          }`}
                        >
                          {n}
                        </button>
                      ) : (
                        <span aria-hidden className="relative z-10 h-1.5 w-1.5 rounded-full bg-bordure-forte" />
                      )}
                    </div>
                    <span aria-hidden className={`mt-1 h-4 text-[11px] whitespace-nowrap text-doux ${etiquette ? "" : "invisible"}`}>
                      {j.date.toLocaleDateString("fr-FR", { day: "numeric", month: "short" })}
                    </span>
                  </li>
                );
              })}
            </ol>
          </div>
          {journee && journee.evenements.length > 0 && <Detail jour={journee.date} evenements={journee.evenements} />}
        </div>
      )}
    </section>
  );
}

function Detail({ jour, evenements }: { jour: Date; evenements: Evenement[] }) {
  const joueurs = useJoueurs();
  // Résumé : « 2 missions confiées, 1 livrable prêt… », dans l'ordre d'importance des familles.
  const comptes = new Map<Evenement["type"], number>();
  for (const e of evenements) comptes.set(e.type, (comptes.get(e.type) ?? 0) + 1);
  const resume = [...comptes].map(([type, n]) => `${n} ${n > 1 ? FAMILLES[type].plusieurs : FAMILLES[type].un}`).join(", ");
  // Dans la journée, du matin au soir.
  const chronologie = [...evenements].sort((a, b) => a.date.localeCompare(b.date));

  const qui = (agent: string | null) => {
    const j = agent ? joueurs[agent as Role] : undefined;
    return j ? `${j.nom} (${METIERS[agent as Role].court})` : "l'équipe";
  };
  const phrase = (e: Evenement) => {
    const reseau = RESEAUX[e.plateforme ?? ""] ?? e.plateforme;
    switch (e.type) {
      case "mission_confiee":
        return `Mission confiée à ${qui(e.agent)} : « ${e.texte} »`;
      case "livrable_pret":
        return `${qui(e.agent)} a livré : « ${e.texte} »`;
      case "livrable_approuve":
        return `Vous avez approuvé le livrable de ${qui(e.agent)} : « ${e.texte} »`;
      case "mission_echec":
        return `La mission de ${qui(e.agent)} n'a pas abouti : « ${e.texte} »`;
      case "publication_programmee":
        return `Publication programmée sur ${reseau} pour le ${new Date(e.echeance!).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" })}`;
      case "publication_publiee":
        return `Publié sur ${reseau}`;
      case "publication_envoyee":
        return "Envoyé en brouillon dans votre appli TikTok";
      case "publication_echec":
        return `Publication sur ${reseau} non faite : ${e.erreur ?? "erreur inconnue"}`;
      case "campagne_creee":
        return `Campagne « ${e.texte} » créée en pause sur ${REGIES[e.plateforme ?? ""] ?? reseau}`;
      case "compte_connecte":
        return `Compte ${reseau} connecté${e.texte ? ` (${e.texte})` : ""}`;
    }
  };

  return (
    <div id="frise-detail" role="region" aria-live="polite" className="border-t border-bordure px-4 py-4">
      <p className="text-sm font-medium first-letter:uppercase">{dateLongue(jour)}</p>
      <p className="mt-0.5 text-[13px] text-doux">{resume}.</p>
      <ol className="mt-3 space-y-2.5">
        {chronologie.map((e, i) => (
          <li key={i} className="flex gap-3 text-[13px]">
            <span className="w-11 shrink-0 text-doux tabular-nums">{heure(e.date)}</span>
            <span aria-hidden className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${FAMILLES[e.type].point}`} />
            <span className="min-w-0 flex-1">
              {phrase(e)}
              {e.lien && (
                <>
                  {" "}
                  ·{" "}
                  <a href={e.lien} target="_blank" rel="noreferrer" className="underline">
                    voir
                  </a>
                </>
              )}
            </span>
          </li>
        ))}
      </ol>
    </div>
  );
}
