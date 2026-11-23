/** Crédits : un porte-monnaie par modèle d'IA, rechargé par carte (Stripe), avec le crédit restant en %.
 *
 * Couleur de la barre selon ce qui reste (vert ≥ 50 %, orange 20–50 %, rouge < 20 %), toujours doublée d'une
 * icône et d'un texte. Quand un modèle n'a plus de crédit, un autre modèle rechargé prend le relais.
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type CreditModele, type Credits as Donnees, type Fournisseur } from "./api";
import { boutonPrincipal, boutonSecondaire } from "./ui";

const euros = (v: number) =>
  new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR", maximumFractionDigits: Math.abs(v) < 1 ? 3 : 2 }).format(v);

/** Ce que fait chaque modèle de mieux, en mots simples. */
const POINTS_FORTS: Record<Fournisseur, string> = {
  claude: "Le plus soigné, cherche sur le web",
  openai: "Polyvalent et rapide",
  gemini: "Rapide et économique",
  deepseek: "Le moins cher",
};

function niveau(m: CreditModele) {
  if (m.pourcentage === null) return { texte: "Pas encore rechargé", couleur: "bg-bordure-forte", icone: "○" };
  if (m.solde_eur <= 0) return { texte: "Épuisé : un autre modèle prend le relais", couleur: "bg-erreur", icone: "⛔" };
  if (m.pourcentage < 20) return { texte: "Bientôt épuisé", couleur: "bg-erreur", icone: "⚠" };
  if (m.pourcentage < 50) return { texte: "À surveiller", couleur: "bg-attente", icone: "◐" };
  return { texte: "Confortable", couleur: "bg-succes", icone: "✓" };
}

export default function Credits({ retour }: { retour: { statut: string; session: string | null } | null }) {
  const client = useQueryClient();
  const credits = useQuery({ queryKey: ["credits"], queryFn: api.credits, refetchInterval: 30_000 });
  // Retour de la page de paiement : on confirme tout de suite le paiement auprès de Stripe.
  const verification = useQuery({
    queryKey: ["recharge", retour?.session],
    queryFn: () => api.verifierRecharge(retour!.session!),
    enabled: retour?.statut === "ok" && !!retour.session,
    retry: 2,
  });
  useEffect(() => {
    if (verification.isSuccess) client.invalidateQueries({ queryKey: ["credits"] });
  }, [verification.isSuccess, client]);

  const d = credits.data;
  return (
    <div className="min-w-0 space-y-6">
        <div>
          <h2 className="text-xl font-semibold tracking-tight">Crédits prépayés</h2>
          <p className="mt-1 text-sm text-doux">
            Chaque modèle d'IA peut avoir son propre crédit, payé d'avance : il est utilisé en premier. Quand il est
            épuisé, la consommation passe sur votre facture du mois si un moyen de paiement est enregistré ; sinon,
            un autre modèle rechargé prend le relais.
          </p>
        </div>

        {retour?.statut === "annulee" && (
          <p role="status" className="rounded-lg border border-bordure bg-fond px-3 py-2 text-sm">
            Paiement annulé : rien n'a été débité.
          </p>
        )}
        {retour?.statut === "ok" && (
          <p role="status" className="rounded-lg border border-succes/40 bg-succes/5 px-3 py-2 text-sm">
            {verification.isPending
              ? "Confirmation du paiement…"
              : verification.data
                ? `Merci ! ${euros(verification.data.montant_eur)} ont été ajoutés au crédit de ${
                    d?.modeles.find((m) => m.fournisseur === verification.data!.fournisseur)?.nom ?? "ce modèle"
                  }.`
                : "Paiement reçu : le crédit apparaîtra dans quelques secondes."}
          </p>
        )}
        {d && !d.facturation_active && (
          <p className="rounded-lg border border-attente/40 bg-attente/5 px-3 py-2 text-sm">
            Les recharges ne sont pas encore activées sur cette installation : l'utilisation des modèles n'est pas
            décomptée pour l'instant.
          </p>
        )}
        {d?.facturation_active && d.mode_test && (
          <p className="rounded-lg border border-info/40 bg-info/5 px-3 py-2 text-sm">
            Mode test : aucun vrai paiement. Sur la page de paiement, utilisez la carte 4242 4242 4242 4242, une date
            future et n'importe quel code.
          </p>
        )}
        {credits.error && <p className="text-sm text-erreur">Les crédits n'ont pas pu être chargés. Réessayez dans un instant.</p>}
        {credits.isLoading && <p className="text-sm text-doux">Chargement des crédits…</p>}

        {d && (
          <ul className="grid gap-3 sm:grid-cols-2">
            {d.modeles.map((m) => (
              <CarteModele key={m.fournisseur} m={m} d={d} />
            ))}
          </ul>
        )}

        {d?.facturation_active && (
          <details className="rounded-lg border border-bordure bg-fond p-4 text-sm">
            <summary className="cursor-pointer font-medium">Avancé : revenus de l'agence</summary>
            <dl className="mt-3 grid gap-3 sm:grid-cols-3">
              <div>
                <dt className="text-doux">Recharges encaissées</dt>
                <dd className="text-lg font-semibold tabular-nums">{euros(d.revenus_recharges_eur)}</dd>
              </div>
              <div>
                <dt className="text-doux">Marge gagnée sur la consommation</dt>
                <dd className="text-lg font-semibold tabular-nums">{euros(d.marge_gagnee_eur)}</dd>
              </div>
              <div>
                <dt className="text-doux">Taux de marge appliqué</dt>
                <dd className="text-lg font-semibold tabular-nums">{Math.round(d.marge * 100)} %</dd>
              </div>
            </dl>
            <p className="mt-3 text-xs text-doux">
              Chaque appel est décompté au prix public du modèle, converti en euros, plus la marge (réglage
              MARGE_CREDITS).
            </p>
          </details>
        )}
    </div>
  );
}

function CarteModele({ m, d }: { m: CreditModele; d: Donnees }) {
  const [montant, setMontant] = useState<number>(d.packs[1] ?? d.packs[0] ?? 25);
  const [autre, setAutre] = useState("");
  const [erreur, setErreur] = useState("");
  const recharger = useMutation({
    mutationFn: (valeur: number) => api.recharger(m.fournisseur, valeur),
    onSuccess: ({ url }) => window.location.assign(url),
  });
  const etat = niveau(m);
  const pourcentage = m.pourcentage ?? 0;
  const envoyer = () => {
    const valeur = autre ? Number(autre.replace(",", ".")) : montant;
    if (!Number.isFinite(valeur) || valeur < d.montant_min || valeur > d.montant_max)
      return setErreur(`Choisissez un montant entre ${d.montant_min} et ${d.montant_max} €.`);
    setErreur("");
    recharger.mutate(valeur);
  };
  const idTitre = `credit-${m.fournisseur}`;

  return (
    <li aria-labelledby={idTitre} className="flex min-w-0 flex-col gap-3 rounded-lg border border-bordure bg-fond p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 id={idTitre} className="font-semibold">
            {m.nom}
          </h3>
          <p className="truncate text-xs text-doux" title={m.modele}>
            {POINTS_FORTS[m.fournisseur]} · {m.modele}
          </p>
        </div>
        <span className="shrink-0 text-right">
          <span className="block text-lg font-semibold tabular-nums">{euros(m.solde_eur)}</span>
          <span className="block text-xs text-doux">restants</span>
        </span>
      </div>

      <div>
        <div
          role="meter"
          aria-label={`Crédit restant ${m.nom}`}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={pourcentage}
          aria-valuetext={m.pourcentage === null ? "Pas encore rechargé" : `${pourcentage} % restant, ${etat.texte}`}
          className="h-2.5 overflow-hidden rounded-full bg-fond-survol"
        >
          <div className={`h-full rounded-full ${etat.couleur} transition-[width]`} style={{ width: `${pourcentage}%` }} />
        </div>
        <div className="mt-1.5 flex flex-wrap items-baseline justify-between gap-x-3 text-[13px]">
          <span>
            <span aria-hidden>{etat.icone}</span> {etat.texte}
          </span>
          <span className="text-doux tabular-nums">
            {m.pourcentage === null ? "—" : `${pourcentage} %`}
            {m.jours_restants !== null && m.solde_eur > 0 && ` · environ ${m.jours_restants} j`}
          </span>
        </div>
        {!m.disponible && (
          <p className="mt-1 text-xs text-doux">Ce modèle n'est pas encore branché sur votre installation.</p>
        )}
      </div>

      {d.facturation_active && (
        <div className="mt-auto space-y-2">
          <div role="group" aria-label={`Montant de la recharge ${m.nom}`} className="flex flex-wrap gap-1.5">
            {d.packs.map((p) => (
              <button
                key={p}
                onClick={() => {
                  setMontant(p);
                  setAutre("");
                }}
                aria-pressed={!autre && montant === p}
                className={`h-8 rounded-md border px-2.5 text-[13px] tabular-nums ${
                  !autre && montant === p ? "border-accent bg-accent-doux font-medium text-accent" : "border-bordure hover:border-bordure-forte"
                }`}
              >
                {p} €
              </button>
            ))}
            <input
              inputMode="decimal"
              value={autre}
              onChange={(e) => setAutre(e.target.value)}
              placeholder="Autre"
              aria-label={`Autre montant en euros pour ${m.nom}`}
              className="h-8 w-20 rounded-md border border-bordure bg-fond px-2 text-[13px] outline-none focus:border-bordure-forte"
            />
          </div>
          <button
            onClick={envoyer}
            disabled={recharger.isPending}
            className={`${m.alerte || m.pourcentage === null ? boutonPrincipal : boutonSecondaire} h-9 w-full`}
          >
            {recharger.isPending ? "Ouverture du paiement…" : `Recharger ${m.nom} · ${autre ? `${autre} €` : `${montant} €`}`}
          </button>
          {(erreur || recharger.error) && <p className="text-[13px] text-erreur">{erreur || recharger.error?.message}</p>}
        </div>
      )}
    </li>
  );
}
