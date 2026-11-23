/** Facturation : vue d'ensemble du mois, moyens de paiement, factures, crédits prépayés et alertes de budget.
 *
 * Paiement après usage : la consommation non couverte par un crédit prépayé part sur une facture mensuelle,
 * prélevée le 1er du mois sur le moyen de paiement par défaut (carte ou SEPA, saisis chez Stripe).
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type CompteFacturation, type DocumentFacture, type Facturation as Donnees, type MoyenPaiement } from "./api";
import Credits from "./Credits";
import { SOURCES } from "./TableauDeBord";
import { boutonPrincipal, boutonSecondaire } from "./ui";

export type Section = "ensemble" | "moyens" | "factures" | "credits" | "alertes";

const SECTIONS: { cle: Section; libelle: string }[] = [
  { cle: "ensemble", libelle: "Vue d'ensemble" },
  { cle: "moyens", libelle: "Moyens de paiement" },
  { cle: "factures", libelle: "Factures" },
  { cle: "credits", libelle: "Crédits prépayés" },
  { cle: "alertes", libelle: "Alertes de budget" },
];

const NOMS_MODELES: Record<string, string> = { claude: "Claude", openai: "GPT", gemini: "Gemini", deepseek: "DeepSeek" };

const euros = (v: number) =>
  new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR", maximumFractionDigits: v !== 0 && Math.abs(v) < 1 ? 3 : 2 }).format(v);
const nomDuMois = (periode: string, decalage = 0) => {
  const [a, m] = periode.split("-").map(Number);
  return new Date(a, m - 1 + decalage, 1).toLocaleDateString("fr-FR", { month: "long", year: "numeric" });
};
const champ =
  "h-10 w-full rounded-md border border-bordure bg-fond px-3 text-sm outline-none focus:border-accent focus:ring-2 focus:ring-accent/15";

export type RetourPaiement = { type: "moyen" | "recharge"; statut: string; session: string | null };

export default function Facturation({ retour, onEntreprise }: { retour: RetourPaiement | null; onEntreprise: () => void }) {
  const [section, setSection] = useState<Section>(
    retour?.type === "recharge" ? "credits" : retour?.type === "moyen" ? "moyens" : "ensemble",
  );
  const facturation = useQuery({ queryKey: ["facturation"], queryFn: api.facturation, refetchInterval: 60_000 });
  const d = facturation.data;

  return (
    <div className="min-w-0 flex-1 overflow-y-auto bg-fond">
      <div className="mx-auto max-w-4xl px-4 pt-8 sm:px-6">
        <h1 className="text-3xl font-medium tracking-tight">Facturation</h1>
      </div>
      {/* Sections en pastilles, qui défilent sur mobile. */}
      <nav aria-label="Sections de la facturation" className="sticky top-0 z-10 bg-fond/95 backdrop-blur">
        <ul className="mx-auto flex max-w-4xl gap-2 overflow-x-auto px-4 py-3 sm:px-6">
          {SECTIONS.map((s) => (
            <li key={s.cle}>
              <button
                onClick={() => setSection(s.cle)}
                aria-current={section === s.cle ? "page" : undefined}
                className={`rounded-full px-4 py-2 text-sm whitespace-nowrap transition-colors ${
                  section === s.cle ? "bg-accent-doux font-medium text-accent" : "bg-fond-doux text-doux hover:bg-fond-survol hover:text-texte"
                }`}
              >
                {s.libelle}
                {s.cle === "alertes" && d?.alertes.some((a) => a.declenchee_ce_mois) && (
                  <span className="ml-2 rounded-full bg-attente/15 px-1.5 text-xs text-attente">franchie</span>
                )}
              </button>
            </li>
          ))}
        </ul>
      </nav>

      <div className="min-w-0">
        <div className="mx-auto max-w-4xl space-y-6 px-4 pt-4 pb-10 sm:px-6">
          {d && !d.active && (
            <p className="rounded-lg border border-attente/40 bg-attente/5 px-3 py-2 text-sm">
              La facturation n'est pas encore activée sur cette installation : rien n'est décompté ni facturé pour
              l'instant. Vous pouvez tout de même parcourir les écrans.
            </p>
          )}
          {d?.active && d.mode_test && (
            <p className="rounded-lg border border-info/30 bg-accent-doux px-3 py-2 text-sm">
              Mode test : aucun vrai paiement. Carte de test 4242 4242 4242 4242 (date future, n'importe quel code),
              ou IBAN de test FR14 2004 1010 0505 0001 3M02 606.
            </p>
          )}
          {facturation.error && (
            <p className="text-sm text-erreur">La facturation n'a pas pu être chargée. Réessayez dans un instant.</p>
          )}
          {facturation.isLoading && <p className="text-sm text-doux">Chargement…</p>}

          {section === "credits" && (
            <Credits retour={retour?.type === "recharge" ? { statut: retour.statut, session: retour.session } : null} />
          )}
          {d && section === "ensemble" && <Ensemble d={d} aller={setSection} />}
          {d && section === "moyens" && <Moyens d={d} retour={retour?.type === "moyen" ? retour : null} onEntreprise={onEntreprise} />}
          {d && section === "factures" && <Factures factures={d.factures} />}
          {d && section === "alertes" && <Alertes d={d} />}
        </div>
      </div>
    </div>
  );
}

function Titre({ titre, texte }: { titre: string; texte: string }) {
  return (
    <div>
      <h2 className="text-xl font-semibold tracking-tight">{titre}</h2>
      <p className="mt-1 text-sm text-doux">{texte}</p>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Vue d'ensemble                                                       */
/* ------------------------------------------------------------------ */

function Ensemble({ d, aller }: { d: Donnees; aller: (s: Section) => void }) {
  const m = d.mois;
  const ht = m.facture_eur;
  const tva = ht * d.tva;
  const avancement = Math.round((m.jours_ecoules / m.jours_mois) * 100);
  const alerteFranchie = d.alertes.filter((a) => a.declenchee_ce_mois).at(-1);

  return (
    <div className="space-y-6">
      <Titre titre="Vue d'ensemble" texte="Ce que l'équipe a consommé ce mois-ci, et ce qui sera facturé." />

      {alerteFranchie && (
        <p role="status" className="rounded-lg border border-attente/40 bg-attente/5 px-3 py-2 text-sm">
          <span aria-hidden>⚠</span> Votre alerte de {euros(alerteFranchie.seuil_eur)} a été franchie ce mois-ci.
        </p>
      )}

      {/* Bandeau bleu : la consommation du mois. */}
      <section aria-labelledby="titre-mois" className="overflow-hidden rounded-xl bg-accent text-white">
        <div className="grid gap-6 p-6 sm:grid-cols-[1.4fr_1fr]">
          <div>
            <h3 id="titre-mois" className="text-sm text-white/80 first-letter:uppercase">
              Consommation de {nomDuMois(m.periode)}
            </h3>
            <p className="mt-1 text-4xl font-semibold tracking-tight tabular-nums">{euros(m.total_eur)}</p>
            <p className="mt-1 text-sm text-white/80">
              Estimation fin de mois : <b className="text-white">{euros(m.projection_eur)}</b>
            </p>
            <div className="mt-4">
              <div
                role="progressbar"
                aria-label="Avancement du mois"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={avancement}
                className="h-1.5 overflow-hidden rounded-full bg-white/25"
              >
                <div className="h-full rounded-full bg-white" style={{ width: `${avancement}%` }} />
              </div>
              <p className="mt-1.5 text-xs text-white/75">
                Jour {m.jours_ecoules} sur {m.jours_mois}
              </p>
            </div>
          </div>
          <dl className="grid grid-cols-2 gap-3 self-end sm:grid-cols-1">
            <div className="rounded-lg bg-white/10 px-3 py-2.5">
              <dt className="text-xs text-white/80">Payé par vos crédits</dt>
              <dd className="text-lg font-semibold tabular-nums">{euros(m.credit_eur)}</dd>
            </div>
            <div className="rounded-lg bg-white/10 px-3 py-2.5">
              <dt className="text-xs text-white/80">Sur la facture du mois (HT)</dt>
              <dd className="text-lg font-semibold tabular-nums">{euros(m.facture_eur)}</dd>
            </div>
          </dl>
        </div>
      </section>

      <div className="grid gap-4 md:grid-cols-2">
        <section aria-labelledby="titre-prochaine" className="rounded-lg border border-bordure bg-fond p-4">
          <h3 id="titre-prochaine" className="text-sm font-medium">
            Prochaine facture
          </h3>
          <p className="mt-0.5 text-xs text-doux first-letter:uppercase">
            Émise le 1er {nomDuMois(m.periode, 1)} pour {nomDuMois(m.periode)}
          </p>
          <dl className="mt-3 space-y-1.5 text-sm">
            {m.lignes_facture.map((l) => (
              <div key={l.fournisseur} className="flex justify-between gap-3">
                <dt className="text-doux">
                  {l.nom} · {l.appels} appel{l.appels > 1 ? "s" : ""}
                </dt>
                <dd className="tabular-nums">{euros(l.montant_ht)}</dd>
              </div>
            ))}
            <div className="flex justify-between gap-3 border-t border-bordure pt-1.5">
              <dt className="text-doux">TVA {Math.round(d.tva * 100)} %</dt>
              <dd className="tabular-nums">{euros(tva)}</dd>
            </div>
            <div className="flex justify-between gap-3 font-semibold">
              <dt>Total TTC à ce jour</dt>
              <dd className="tabular-nums">{euros(ht + tva)}</dd>
            </div>
          </dl>
          <p className="mt-3 text-[13px] text-doux">
            {d.a_un_moyen ? (
              "Prélevée automatiquement sur votre moyen de paiement par défaut."
            ) : (
              <>
                Aucun moyen de paiement enregistré : la facture vous sera envoyée par e-mail.{" "}
                <button onClick={() => aller("moyens")} className="font-medium text-accent underline underline-offset-2">
                  Ajouter une carte ou un IBAN
                </button>
              </>
            )}
          </p>
        </section>

        <Repartition titre="Par modèle" valeurs={m.par_modele} noms={NOMS_MODELES} />
      </div>
      <Repartition titre="Par service" valeurs={m.par_service} noms={SOURCES} />
    </div>
  );
}

/** Barres horizontales d'une seule série (bleu), libellées directement, triées par montant. */
function Repartition({ titre, valeurs, noms }: { titre: string; valeurs: Record<string, number>; noms: Record<string, string> }) {
  const lignes = Object.entries(valeurs).sort((a, b) => b[1] - a[1]);
  const max = Math.max(...lignes.map(([, v]) => v), 0);
  return (
    <section className="rounded-lg border border-bordure bg-fond p-4">
      <h3 className="text-sm font-medium">{titre}</h3>
      {lignes.length === 0 ? (
        <p className="mt-3 text-[13px] text-doux">Rien de consommé ce mois-ci pour l'instant.</p>
      ) : (
        <ul className="mt-3 space-y-2.5">
          {lignes.map(([cle, v]) => (
            <li key={cle} className="text-[13px]">
              <div className="flex justify-between gap-3">
                <span className="truncate">{noms[cle] ?? cle}</span>
                <span className="tabular-nums text-doux">{euros(v)}</span>
              </div>
              <div aria-hidden className="mt-1 h-1.5 overflow-hidden rounded-full bg-fond-survol">
                <div className="h-full rounded-full bg-accent" style={{ width: `${max ? (v / max) * 100 : 0}%` }} />
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/* ------------------------------------------------------------------ */
/* Moyens de paiement                                                   */
/* ------------------------------------------------------------------ */

const PAYS: Record<string, string> = {
  FR: "France", BE: "Belgique", CH: "Suisse", LU: "Luxembourg", MC: "Monaco", DE: "Allemagne", ES: "Espagne",
  IT: "Italie", NL: "Pays-Bas", PT: "Portugal", GB: "Royaume-Uni", CA: "Canada", MA: "Maroc", DZ: "Algérie",
  TN: "Tunisie", SN: "Sénégal", CI: "Côte d'Ivoire",
};

function IconeCarte() {
  return (
    <svg aria-hidden viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.6">
      <rect x="2.5" y="5" width="19" height="14" rx="2.5" />
      <path d="M2.5 9.5h19M6 15h4" strokeLinecap="round" />
    </svg>
  );
}

function IconeBanque() {
  return (
    <svg aria-hidden viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round">
      <path d="M3 9.5 12 4l9 5.5M5 10v7M9.7 10v7M14.3 10v7M19 10v7M3.5 20h17" strokeLinecap="round" />
    </svg>
  );
}

function IconeCadenas() {
  return (
    <svg aria-hidden viewBox="0 0 24 24" className="h-4 w-4 shrink-0" fill="none" stroke="currentColor" strokeWidth="1.8">
      <rect x="5" y="10.5" width="14" height="10" rx="2" />
      <path d="M8 10.5V7.5a4 4 0 0 1 8 0v3" />
    </svg>
  );
}

function Moyens({ d, retour, onEntreprise }: { d: Donnees; retour: RetourPaiement | null; onEntreprise: () => void }) {
  const client = useQueryClient();
  const moyens = useQuery({ queryKey: ["moyens"], queryFn: api.moyens, enabled: d.active });
  const confirmation = useQuery({
    queryKey: ["moyen-confirme", retour?.session],
    queryFn: () => api.confirmerMoyen(retour!.session!),
    enabled: retour?.statut === "ok" && !!retour.session,
  });
  useEffect(() => {
    if (confirmation.isSuccess) {
      client.invalidateQueries({ queryKey: ["moyens"] });
      client.invalidateQueries({ queryKey: ["facturation"] });
    }
  }, [confirmation.isSuccess, client]);
  const ajouter = useMutation({
    mutationFn: (type?: "carte" | "sepa") => api.ajouterMoyen(type),
    onSuccess: ({ url }) => window.location.assign(url),
  });
  const rafraichir = () => {
    client.invalidateQueries({ queryKey: ["moyens"] });
    client.invalidateQueries({ queryKey: ["facturation"] });
  };
  const defaut = useMutation({ mutationFn: api.moyenParDefaut, onSuccess: rafraichir });
  const retirer = useMutation({ mutationFn: api.retirerMoyen, onSuccess: rafraichir });
  const erreur = ajouter.error ?? defaut.error ?? retirer.error ?? moyens.error;
  const liste = moyens.data ?? [];
  const vide = !d.active || (moyens.isSuccess && liste.length === 0);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <Titre titre="Moyens de paiement" texte="Le moyen par défaut règle votre facture mensuelle, le 1er de chaque mois." />
        {!vide && (
          <button onClick={() => ajouter.mutate(undefined)} disabled={ajouter.isPending} className={boutonPrincipal}>
            {ajouter.isPending ? "Ouverture…" : "Ajouter un moyen de paiement"}
          </button>
        )}
      </div>

      {retour?.statut === "annule" && (
        <p role="status" className="rounded-lg border border-bordure bg-fond px-3 py-2 text-sm">
          Ajout annulé : aucun moyen de paiement n'a été enregistré.
        </p>
      )}
      {retour?.statut === "ok" && (
        <p role="status" className="rounded-lg border border-succes/40 bg-succes/5 px-3 py-2 text-sm">
          {confirmation.isPending ? "Enregistrement en cours…" : "✓ Moyen de paiement enregistré."}
        </p>
      )}
      {moyens.isLoading && d.active && <p className="text-sm text-doux">Chargement…</p>}

      {vide ? (
        <section aria-labelledby="titre-choix" className="space-y-3">
          <h3 id="titre-choix" className="text-sm font-medium">
            Choisissez comment régler vos factures
          </h3>
          <div className="grid gap-3 sm:grid-cols-2">
            {(
              [
                ["carte", "Carte bancaire", "Visa, Mastercard, CB, American Express", "Débitée le jour de la facture", "Ajouter une carte"],
                ["sepa", "Prélèvement SEPA", "IBAN d'un compte bancaire de la zone euro", "Débité sous 2 à 5 jours ouvrés", "Ajouter un IBAN"],
              ] as const
            ).map(([type, titre, detail, delai, action]) => (
              <div key={type} className="flex flex-col gap-4 rounded-lg border border-bordure bg-fond p-5">
                <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-accent-doux text-accent">
                  {type === "carte" ? <IconeCarte /> : <IconeBanque />}
                </span>
                <div>
                  <p className="font-medium">{titre}</p>
                  <p className="mt-0.5 text-[13px] text-doux">{detail}</p>
                  <p className="mt-0.5 text-[13px] text-doux">{delai}</p>
                </div>
                <button
                  onClick={() => ajouter.mutate(type)}
                  disabled={!d.active || ajouter.isPending}
                  className={`${type === "carte" ? boutonPrincipal : boutonSecondaire} mt-auto`}
                >
                  {ajouter.isPending && ajouter.variables === type ? "Ouverture…" : action}
                </button>
              </div>
            ))}
          </div>
          <p className="text-[13px] text-doux">
            Sans moyen de paiement, l'équipe travaille uniquement avec vos crédits prépayés.
          </p>
        </section>
      ) : (
        liste.length > 0 && (
          <ul aria-label="Vos moyens de paiement" className="divide-y divide-bordure overflow-hidden rounded-lg border border-bordure bg-fond">
            {liste.map((m) => (
              <LigneMoyen
                key={m.id}
                m={m}
                occupe={defaut.isPending || retirer.isPending}
                parDefaut={() => defaut.mutate(m.id)}
                retirer={() => {
                  if (window.confirm(`Retirer ${m.libelle} se terminant par ${m.derniers} ?`)) retirer.mutate(m.id);
                }}
              />
            ))}
          </ul>
        )
      )}
      {erreur && <p className="text-[13px] text-erreur">{erreur.message}</p>}

      <FactureA compte={d.compte} onEntreprise={onEntreprise} />

      <p className="flex items-start gap-2 text-xs text-doux">
        <IconeCadenas />
        <span>
          Paiements sécurisés par Stripe, certifié PCI DSS niveau 1. Vos coordonnées bancaires sont saisies et
          conservées chez Stripe : Simplmarket ne voit jamais votre numéro de carte ni votre IBAN.
        </span>
      </p>
    </div>
  );
}

function LigneMoyen({ m, occupe, parDefaut, retirer }: { m: MoyenPaiement; occupe: boolean; parDefaut: () => void; retirer: () => void }) {
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3.5">
      <span
        aria-hidden
        className="flex h-9 w-12 shrink-0 items-center justify-center rounded-md border border-bordure bg-fond-doux text-doux"
      >
        {m.type === "carte" ? <IconeCarte /> : <IconeBanque />}
      </span>
      <span className="min-w-0 flex-1 basis-40">
        <span className="block text-sm font-medium">
          {m.type === "carte" ? m.libelle : `${m.libelle}${m.pays ? ` · IBAN ${m.pays}` : ""}`}{" "}
          <span className="tabular-nums text-doux">•••• {m.derniers}</span>
        </span>
        <span className={`block text-xs ${m.expiree ? "text-erreur" : "text-doux"}`}>
          {m.type === "sepa" ? "Mandat de prélèvement actif" : m.expiree ? `Expirée depuis ${m.expiration}` : `Expire ${m.expiration}`}
        </span>
      </span>
      {m.defaut && <span className="rounded-full bg-accent-doux px-2 py-0.5 text-xs font-medium text-accent">Par défaut</span>}
      <span className="flex gap-1">
        {!m.defaut && (
          <button onClick={parDefaut} disabled={occupe} className="h-8 rounded-md px-2.5 text-[13px] text-accent hover:bg-accent-doux">
            Définir par défaut
          </button>
        )}
        <button
          onClick={retirer}
          disabled={occupe}
          aria-label={`Retirer ${m.libelle} se terminant par ${m.derniers}`}
          className="h-8 rounded-md px-2.5 text-[13px] text-doux hover:bg-erreur/10 hover:text-erreur"
        >
          Retirer
        </button>
      </span>
    </li>
  );
}

/** Récapitulatif « Facturé à » ; les informations se modifient dans Votre entreprise. */
function FactureA({ compte, onEntreprise }: { compte: CompteFacturation; onEntreprise: () => void }) {
  const lignes = [
    compte.raison_sociale,
    compte.adresse,
    [compte.code_postal, compte.ville].filter(Boolean).join(" "),
    compte.pays && PAYS[compte.pays] ? PAYS[compte.pays] : compte.pays,
  ].filter(Boolean);
  const renseigne = !!(compte.raison_sociale || compte.adresse || compte.email);
  return (
    <section aria-labelledby="titre-facture-a" className="flex flex-wrap items-start gap-4 rounded-lg border border-bordure bg-fond p-4">
      <div className="min-w-0 flex-1 basis-56">
        <h3 id="titre-facture-a" className="text-sm font-medium">
          Facturé à
        </h3>
        {renseigne ? (
          <div className="mt-1.5 text-[13px] leading-relaxed text-doux">
            {lignes.map((l) => (
              <p key={l}>{l}</p>
            ))}
            {compte.email && <p>{compte.email}</p>}
            {compte.tva_intracom && <p>TVA : {compte.tva_intracom}</p>}
          </div>
        ) : (
          <p className="mt-1 text-[13px] text-doux">
            Pas encore renseigné : vos factures porteront seulement l'e-mail du compte Stripe.
          </p>
        )}
      </div>
      <button onClick={onEntreprise} className={`${boutonSecondaire} h-8 px-3 text-[13px]`}>
        {renseigne ? "Modifier" : "Renseigner"}
      </button>
    </section>
  );
}

/** Informations de facturation (facultatives), affichées dans « Votre entreprise ». */
export function InfosFacturation() {
  const client = useQueryClient();
  const facturation = useQuery({ queryKey: ["facturation"], queryFn: api.facturation });
  const [valeurs, setValeurs] = useState<CompteFacturation | null>(null);
  useEffect(() => {
    if (facturation.data && !valeurs) setValeurs(facturation.data.compte);
  }, [facturation.data, valeurs]);
  const enregistrer = useMutation({
    mutationFn: () => api.enregistrerCompte(valeurs!),
    onSuccess: () => client.invalidateQueries({ queryKey: ["facturation"] }),
  });
  if (!valeurs) return null;
  const champs: { cle: keyof CompteFacturation; libelle: string; aide: string; large?: boolean; type?: string; auto?: string }[] = [
    { cle: "raison_sociale", libelle: "Raison sociale", aide: "Boulangerie Dupont SARL", auto: "organization" },
    { cle: "email", libelle: "E-mail de facturation", aide: "compta@boulangerie-dupont.fr", type: "email", auto: "email" },
    { cle: "adresse", libelle: "Adresse", aide: "12 rue de la République", large: true, auto: "street-address" },
    { cle: "code_postal", libelle: "Code postal", aide: "69003", auto: "postal-code" },
    { cle: "ville", libelle: "Ville", aide: "Lyon", auto: "address-level2" },
    { cle: "tva_intracom", libelle: "N° de TVA intracommunautaire", aide: "FR 12 345678901" },
  ];
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        enregistrer.mutate();
      }}
      className="overflow-hidden rounded-lg border border-bordure bg-fond"
    >
      <div className="space-y-5 p-6">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-lg font-semibold tracking-tight">Informations de facturation</h2>
            <span className="rounded-full bg-accent-doux px-2 py-0.5 text-xs font-medium text-accent">Facultatif</span>
          </div>
          <p className="mt-1 text-sm text-doux">
            Elles figurent sur vos factures. Utiles pour une facture au nom de votre société et pour récupérer la TVA.
          </p>
        </div>
        <div className="grid gap-5 sm:grid-cols-2">
          {champs.map((c) => (
            <label key={c.cle} className={`block space-y-1.5 ${c.large ? "sm:col-span-2" : ""}`}>
              <span className="text-[13px] text-doux">{c.libelle}</span>
              <input
                type={c.type ?? "text"}
                autoComplete={c.auto}
                value={valeurs[c.cle]}
                placeholder={c.aide}
                onChange={(e) => setValeurs({ ...valeurs, [c.cle]: e.target.value })}
                className={`${champ} placeholder:text-doux/70`}
              />
            </label>
          ))}
          <label className="block space-y-1.5">
            <span className="text-[13px] text-doux">Pays</span>
            <select
              autoComplete="country"
              value={valeurs.pays || "FR"}
              onChange={(e) => setValeurs({ ...valeurs, pays: e.target.value })}
              className={champ}
            >
              {Object.entries(PAYS).map(([code, nom]) => (
                <option key={code} value={code}>
                  {nom}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>
      <div className="flex items-center gap-3 border-t border-bordure bg-fond-doux px-6 py-3">
        <p className="text-sm text-doux">
          {enregistrer.isSuccess
            ? "Informations enregistrées."
            : enregistrer.error
              ? enregistrer.error.message
              : "Apparaissent sur les prochaines factures."}
        </p>
        <button type="submit" disabled={enregistrer.isPending} className={`${boutonPrincipal} ml-auto`}>
          Enregistrer
        </button>
      </div>
    </form>
  );
}

/* ------------------------------------------------------------------ */
/* Factures                                                             */
/* ------------------------------------------------------------------ */

const STATUTS: Record<DocumentFacture["statut"], { texte: string; classe: string; icone: string }> = {
  payee: { texte: "Payée", classe: "bg-succes/10 text-succes", icone: "✓" },
  a_payer: { texte: "À payer", classe: "bg-accent-doux text-accent", icone: "◷" },
  echec: { texte: "Paiement refusé", classe: "bg-erreur/10 text-erreur", icone: "⚠" },
};

function Factures({ factures }: { factures: DocumentFacture[] }) {
  return (
    <div className="space-y-6">
      <Titre
        titre="Factures"
        texte="Une facture par mois pour la consommation hors crédits, et une facture pour chaque recharge."
      />
      {factures.length === 0 ? (
        <p className="rounded-lg border border-dashed border-bordure-forte bg-fond p-6 text-center text-sm text-doux">
          Aucune facture pour l'instant. La première arrivera le 1er du mois prochain, ou dès votre première recharge.
        </p>
      ) : (
        <ul className="divide-y divide-bordure overflow-hidden rounded-lg border border-bordure bg-fond">
          {factures.map((f) => {
            const statut = STATUTS[f.statut];
            return (
              <li key={f.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3 text-[13px]">
                <span className="w-24 shrink-0 text-doux tabular-nums">
                  {new Date(f.date).toLocaleDateString("fr-FR", { dateStyle: "medium" })}
                </span>
                <span className="min-w-0 flex-1 basis-40">
                  <span className="block font-medium">{f.libelle}</span>
                  {f.numero && <span className="block text-xs text-doux">N° {f.numero}</span>}
                  {f.statut === "echec" && f.erreur && <span className="block text-xs text-erreur">{f.erreur}</span>}
                </span>
                <span className="font-semibold tabular-nums">{euros(f.montant_ttc)} TTC</span>
                <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${statut.classe}`}>
                  <span aria-hidden>{statut.icone}</span> {statut.texte}
                </span>
                <span className="flex gap-3">
                  {f.statut !== "payee" && f.lien && (
                    <a href={f.lien} target="_blank" rel="noreferrer" className="font-medium text-accent underline underline-offset-2">
                      Payer
                    </a>
                  )}
                  {f.pdf ? (
                    <a href={f.pdf} target="_blank" rel="noreferrer" className="text-accent underline underline-offset-2">
                      PDF<span className="sr-only"> de {f.libelle}</span>
                    </a>
                  ) : (
                    <span className="text-doux">PDF à venir</span>
                  )}
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Alertes de budget                                                    */
/* ------------------------------------------------------------------ */

function Alertes({ d }: { d: Donnees }) {
  const client = useQueryClient();
  const [seuil, setSeuil] = useState("");
  const [email, setEmail] = useState(false);
  const [erreur, setErreur] = useState("");
  const rafraichir = () => client.invalidateQueries({ queryKey: ["facturation"] });
  const ajouter = useMutation({
    mutationFn: (valeur: number) => api.ajouterAlerte(valeur, email),
    onSuccess: () => {
      setSeuil("");
      rafraichir();
    },
  });
  const supprimer = useMutation({ mutationFn: api.supprimerAlerte, onSuccess: rafraichir });
  const depense = d.mois.total_eur;
  const max = Math.max(depense, ...d.alertes.map((a) => a.seuil_eur), 1);

  return (
    <div className="space-y-6">
      <Titre
        titre="Alertes de budget"
        texte="Soyez prévenu quand la dépense du mois dépasse un montant. Chaque alerte se déclenche une fois par mois."
      />

      <section aria-labelledby="titre-seuils" className="rounded-lg border border-bordure bg-fond p-4">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 id="titre-seuils" className="text-sm font-medium first-letter:uppercase">
            Dépense de {nomDuMois(d.mois.periode)}
          </h3>
          <span className="text-sm font-semibold tabular-nums">{euros(depense)}</span>
        </div>
        {/* Jauge de la dépense, avec un repère par seuil. */}
        <div className="relative mt-3 h-2.5 rounded-full bg-fond-survol">
          <div
            role="meter"
            aria-label="Dépense du mois"
            aria-valuemin={0}
            aria-valuemax={Math.round(max)}
            aria-valuenow={Math.round(depense)}
            className="h-full rounded-full bg-accent"
            style={{ width: `${(depense / max) * 100}%` }}
          />
          {d.alertes.map((a) => (
            <span
              key={a.id}
              aria-hidden
              title={`Alerte à ${euros(a.seuil_eur)}`}
              className={`absolute -top-1 h-4.5 w-0.5 rounded-full ${a.declenchee_ce_mois ? "bg-attente" : "bg-texte"}`}
              style={{ left: `calc(${(a.seuil_eur / max) * 100}% - 1px)` }}
            />
          ))}
        </div>
      </section>

      {d.alertes.length > 0 && (
        <ul className="divide-y divide-bordure rounded-lg border border-bordure bg-fond">
          {d.alertes.map((a) => (
            <li key={a.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3 text-[13px]">
              <span className="text-sm font-semibold tabular-nums">{euros(a.seuil_eur)}</span>
              <span className="text-doux">{a.par_email ? "Dans l'appli et par e-mail" : "Dans l'appli"}</span>
              <span className={a.declenchee_ce_mois ? "text-attente" : "text-doux"}>
                {a.declenchee_ce_mois && a.declenchee_le ? (
                  <>
                    <span aria-hidden>⚠</span> Franchie le{" "}
                    {new Date(a.declenchee_le).toLocaleDateString("fr-FR", { day: "numeric", month: "long" })}
                  </>
                ) : (
                  "Pas encore atteinte ce mois-ci"
                )}
              </span>
              <button
                onClick={() => supprimer.mutate(a.id)}
                disabled={supprimer.isPending}
                aria-label={`Supprimer l'alerte à ${euros(a.seuil_eur)}`}
                className="ml-auto text-doux underline hover:text-erreur"
              >
                Supprimer
              </button>
            </li>
          ))}
        </ul>
      )}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          const valeur = Number(seuil.replace(",", "."));
          if (!Number.isFinite(valeur) || valeur <= 0) return setErreur("Indiquez un montant en euros, par exemple 50.");
          setErreur("");
          ajouter.mutate(valeur);
        }}
        className="space-y-3 rounded-lg border border-bordure bg-fond p-4"
      >
        <h3 className="text-sm font-medium">Nouvelle alerte</h3>
        <div className="flex flex-wrap items-end gap-3">
          <label className="space-y-1 text-[13px]">
            <span className="text-doux">Prévenir à partir de (€ par mois)</span>
            <input inputMode="decimal" value={seuil} onChange={(e) => setSeuil(e.target.value)} placeholder="50" className={`${champ} w-40`} />
          </label>
          <label className={`flex h-9 items-center gap-2 text-[13px] ${d.email_possible && d.compte.email ? "" : "opacity-50"}`}>
            <input
              type="checkbox"
              checked={email}
              disabled={!d.email_possible || !d.compte.email}
              onChange={(e) => setEmail(e.target.checked)}
            />
            Aussi par e-mail
          </label>
          <button type="submit" disabled={ajouter.isPending} className={boutonPrincipal}>
            {ajouter.isPending ? "Ajout…" : "Ajouter l'alerte"}
          </button>
        </div>
        {(!d.email_possible || !d.compte.email) && (
          <p className="text-xs text-doux">
            {!d.compte.email
              ? "Pour recevoir les alertes par e-mail, renseignez l'e-mail de facturation (Moyens de paiement)."
              : "L'envoi d'e-mails n'est pas configuré sur cette installation : les alertes s'affichent dans l'appli."}
          </p>
        )}
        {(erreur || ajouter.error) && <p className="text-[13px] text-erreur">{erreur || ajouter.error?.message}</p>}
      </form>
    </div>
  );
}
