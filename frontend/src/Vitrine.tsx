import { useCallback, useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api, type Conseil, type DemandeAudit, type FournisseurAudit, type Moi, type NiveauRgpd } from "./api";
import FenetreAcces from "./Acces";
import { Logo, boutonPrincipal, boutonSecondaire } from "./ui";

type Page = "accueil" | "audit";
type Intention = "connexion" | "inscription";

const eur = (n: number, decimales = 2) =>
  n.toLocaleString("fr-FR", { style: "currency", currency: "EUR", minimumFractionDigits: decimales, maximumFractionDigits: decimales });

/** Site public : présentation de Simplmarket, audit gratuit, et accès (connexion / inscription) en fenêtre. */
export default function Vitrine({ onConnecte }: { onConnecte: (moi: Moi) => void }) {
  const [page, setPage] = useState<Page>(() => (window.location.hash === "#audit" ? "audit" : "accueil"));
  const [acces, setAcces] = useState<Intention | null>(null);
  const vitrine = useQuery({ queryKey: ["vitrine"], queryFn: api.vitrine, staleTime: 3_600_000 });

  useEffect(() => {
    const suivre = () => setPage(window.location.hash === "#audit" ? "audit" : "accueil");
    window.addEventListener("hashchange", suivre);
    return () => window.removeEventListener("hashchange", suivre);
  }, []);

  // Lien vers une section de l'accueil, depuis n'importe quelle page.
  const allerA = (section: string) => {
    if (page !== "accueil") {
      window.location.hash = "";
      setPage("accueil");
    }
    requestAnimationFrame(() => document.getElementById(section)?.scrollIntoView({ behavior: "smooth" }));
  };
  const ouvrirAudit = () => {
    window.location.hash = "audit";
    setPage("audit");
    window.scrollTo({ top: 0 });
  };
  const fermer = useCallback(() => setAcces(null), []);
  useRevele(page, vitrine.isSuccess);

  return (
    <div className="min-h-dvh bg-fond text-texte">
      <a href="#contenu" className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-50 focus:rounded-full focus:bg-fond focus:px-4 focus:py-2">
        Aller au contenu
      </a>
      <Entete page={page} allerA={allerA} ouvrirAudit={ouvrirAudit} ouvrirAcces={setAcces} />
      {/* La clé relance l'animation d'entrée à chaque changement de page. */}
      <main id="contenu" key={page} className="entree-page">
        {page === "accueil" ? (
          <Accueil
            fournisseurs={vitrine.data?.fournisseurs ?? []}
            packs={vitrine.data?.packs ?? []}
            commencer={() => setAcces("inscription")}
            ouvrirAudit={ouvrirAudit}
          />
        ) : (
          <Audit commencer={() => setAcces("inscription")} />
        )}
      </main>
      <PiedDePage allerA={allerA} ouvrirAudit={ouvrirAudit} />
      {acces && <FenetreAcces intention={acces} onFermer={fermer} onConnecte={onConnecte} />}
    </div>
  );
}

/** Révèle les blocs « .revele » quand ils entrent à l'écran (relancé à chaque page). */
function useRevele(page: Page, pret: boolean) {
  useEffect(() => {
    const blocs = document.querySelectorAll<HTMLElement>(".revele:not(.visible)");
    if (!("IntersectionObserver" in window)) {
      blocs.forEach((b) => b.classList.add("visible"));
      return;
    }
    const observateur = new IntersectionObserver(
      (entrees) =>
        entrees.forEach((e) => {
          if (e.isIntersecting) {
            e.target.classList.add("visible");
            observateur.unobserve(e.target);
          }
        }),
      { rootMargin: "0px 0px -8% 0px" },
    );
    blocs.forEach((b) => observateur.observe(b));
    return () => observateur.disconnect();
  }, [page, pret]);
}

/* ------------------------------------------------------------------ */

function Entete({
  page,
  allerA,
  ouvrirAudit,
  ouvrirAcces,
}: {
  page: Page;
  allerA: (s: string) => void;
  ouvrirAudit: () => void;
  ouvrirAcces: (i: Intention) => void;
}) {
  const lien = "rounded-full px-3 py-2 text-sm text-doux transition-colors hover:bg-fond-doux hover:text-texte";
  return (
    <header className="sticky top-0 z-40 border-b border-bordure/70 bg-fond/85 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-2 px-4 sm:px-6">
        <button onClick={() => allerA("haut")} className="flex items-center gap-2 rounded-full py-1.5 pr-2 text-lg">
          <Logo />
          <span className="font-medium">Simplmarket</span>
        </button>
        <nav aria-label="Sections" className="ml-4 hidden items-center gap-1 md:flex">
          <button onClick={() => allerA("produit")} className={lien}>Produit</button>
          <button onClick={ouvrirAudit} aria-current={page === "audit" ? "page" : undefined} className={`${lien} ${page === "audit" ? "bg-accent-doux text-accent-fort" : ""}`}>
            Audit gratuit
          </button>
          <button onClick={() => allerA("tarifs")} className={lien}>Tarifs</button>
          <button onClick={() => allerA("rgpd")} className={lien}>RGPD</button>
        </nav>
        <div className="ml-auto flex items-center gap-1 sm:gap-2">
          {/* Téléphone : l'audit reste accessible depuis le héros, l'en-tête garde l'essentiel. */}
          <button onClick={ouvrirAudit} className={`${lien} hidden sm:inline-flex md:hidden`}>Audit</button>
          <button onClick={() => ouvrirAcces("connexion")} className={`${lien} whitespace-nowrap`}>
            <span className="sm:hidden">Connexion</span>
            <span className="hidden sm:inline">Se connecter</span>
          </button>
          <button onClick={() => ouvrirAcces("inscription")} className={`${boutonPrincipal} whitespace-nowrap px-4`}>
            Commencer
          </button>
        </div>
      </div>
    </header>
  );
}

/* ------------------------------------------------------------------ */
/* Accueil                                                              */
/* ------------------------------------------------------------------ */

// Une teinte par expert, pour que chacun ait son visage.
const DEGRADES = [
  "linear-gradient(135deg,#0b57d0,#3b82f6)",
  "linear-gradient(135deg,#0e7490,#22d3ee)",
  "linear-gradient(135deg,#6d28d9,#a78bfa)",
  "linear-gradient(135deg,#be185d,#f472b6)",
  "linear-gradient(135deg,#c2410c,#fb923c)",
  "linear-gradient(135deg,#047857,#34d399)",
];

const EXPERTS = [
  { nom: "Léa", metier: "Contenu", texte: "Articles, newsletters, fiches produits et pages de votre site, dans votre ton." },
  { nom: "Hugo", metier: "SEO", texte: "Audit de vos pages, mots-clés locaux et plan pour mieux remonter sur Google." },
  { nom: "Sarah", metier: "Publicité", texte: "Campagnes Google, Meta et LinkedIn prêtes à lancer, créées en pause." },
  { nom: "Karim", metier: "Veille", texte: "Ce que font vos concurrents, les tendances de votre marché, chaque semaine." },
  { nom: "Inès", metier: "Réseaux sociaux", texte: "Posts programmés et réponses à vos commentaires, à relire avant envoi." },
  { nom: "Thomas", metier: "Résultats", texte: "Un bilan clair de ce qui marche, et des prochaines actions à mener." },
];

function Accueil({
  fournisseurs,
  packs,
  commencer,
  ouvrirAudit,
}: {
  fournisseurs: FournisseurAudit[];
  packs: number[];
  commencer: () => void;
  ouvrirAudit: () => void;
}) {
  return (
    <>
      {/* Héros */}
      <section id="haut" className="relative overflow-hidden">
        <div aria-hidden className="pointer-events-none absolute inset-0">
          <div className="trame absolute inset-0" />
          <div className="halo -top-24 left-[8%] h-80 w-80 bg-[#93c5fd]/60" />
          <div className="halo top-10 right-[6%] h-96 w-96 bg-[#a5b4fc]/45" style={{ animationDelay: "-6s" }} />
          <div className="halo top-72 left-[38%] h-72 w-72 bg-[#67e8f9]/35" style={{ animationDelay: "-11s" }} />
        </div>
        <div className="relative mx-auto grid max-w-6xl items-center gap-12 px-4 pt-16 pb-20 sm:px-6 lg:grid-cols-[1.05fr_1fr] lg:pt-24">
          <div>
            <p className="inline-flex items-center gap-2 rounded-full border border-bordure bg-fond/80 px-3 py-1 text-xs text-doux shadow-sm backdrop-blur">
              <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-succes" />
              Agence marketing IA, pensée pour les entreprises européennes
            </p>
            <h1 className="mt-5 text-[42px] leading-[1.02] font-semibold tracking-[-0.045em] sm:text-[64px]">
              Votre équipe marketing,
              <br />
              <span className="texte-degrade">prête en une minute.</span>
            </h1>
            <p className="mt-5 max-w-xl text-lg leading-relaxed text-doux">
              Six experts IA rédigent, optimisent et publient pour votre entreprise. Vous validez chaque livrable
              avant qu'il parte, et vous ne payez que ce que vous consommez.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <button onClick={commencer} className={`${boutonPrincipal} px-6 py-3 text-[15px]`}>
                Commencer gratuitement
              </button>
              <button onClick={ouvrirAudit} className={`${boutonSecondaire} px-6 py-3 text-[15px]`}>
                Faire l'audit en 2 minutes
              </button>
            </div>
            <ul className="mt-8 flex flex-wrap gap-x-6 gap-y-2 text-sm text-doux">
              {["Sans engagement", "Démo gratuite incluse", "Modèles conformes au RGPD mis en avant"].map((t) => (
                <li key={t} className="flex items-center gap-2">
                  <Coche /> {t}
                </li>
              ))}
            </ul>
          </div>
          <ApercuMission />
        </div>
      </section>

      {/* Produit */}
      <section id="produit" className="oblique scroll-mt-20 bg-fond-doux">
        <div className="revele mx-auto max-w-6xl px-4 py-28 sm:px-6">
          <Intitule
            sur="Produit"
            titre="Six experts, un seul interlocuteur"
            texte="Vous décrivez votre besoin en une phrase. Claire, la coordinatrice, le confie au bon expert, puis une relecture vérifie le livrable avant de vous le présenter."
          />
          <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {EXPERTS.map((e, i) => (
              <article key={e.nom} className="carte-vivante rounded-3xl border border-bordure bg-fond p-6">
                <div className="flex items-center gap-3">
                  <span
                    className="flex h-11 w-11 items-center justify-center rounded-2xl font-semibold text-white shadow-[0_6px_16px_-6px_rgba(11,87,208,0.6)]"
                    style={{ background: DEGRADES[i % DEGRADES.length] }}
                  >
                    {e.nom[0]}
                  </span>
                  <div>
                    <h3 className="font-medium">{e.nom}</h3>
                    <p className="text-xs text-doux">{e.metier}</p>
                  </div>
                </div>
                <p className="mt-4 text-sm leading-relaxed text-doux">{e.texte}</p>
              </article>
            ))}
          </div>

          <ol className="mt-16 grid gap-6 md:grid-cols-3">
            {[
              ["Décrivez votre entreprise", "Votre site suffit : l'équipe en déduit votre secteur, votre cible et votre ton."],
              ["Confiez une mission", "« Trois posts LinkedIn pour notre nouvelle offre » : le bon expert s'en charge."],
              ["Validez, puis publiez", "Rien ne part sans votre accord. Publication immédiate ou programmée."],
            ].map(([titre, texte], i) => (
              <li key={titre} className="flex gap-4">
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[linear-gradient(135deg,#0b57d0,#06b6d4)] text-sm font-semibold text-white shadow-[0_6px_14px_-6px_rgba(11,87,208,0.7)]">
                  {i + 1}
                </span>
                <div>
                  <h3 className="font-medium">{titre}</h3>
                  <p className="mt-1 text-sm leading-relaxed text-doux">{texte}</p>
                </div>
              </li>
            ))}
          </ol>
        </div>
      </section>

      {/* RGPD */}
      <section id="rgpd" className="scroll-mt-20">
        <div className="revele mx-auto max-w-6xl px-4 py-20 sm:px-6">
          <Intitule
            sur="RGPD"
            titre="Vos données d'abord, parce que nous sommes en Europe"
            texte="Chaque modèle d'IA est classé selon la protection qu'il offre à vos données. Vous choisissez le modèle de chaque expert, et l'audit vous recommande le plus sûr pour votre activité."
          />
          <TableauRgpd fournisseurs={fournisseurs} />
          <div className="mt-8 grid gap-4 md:grid-cols-3">
            {[
              ["Vous gardez la main", "Chaque livrable attend votre validation. Les campagnes sont créées en pause."],
              ["Données isolées", "Chaque entreprise a son espace : vos missions et vos comptes ne sont visibles que de vous."],
              ["Jamais revendues", "Vos données servent uniquement à produire vos livrables."],
            ].map(([titre, texte]) => (
              <div key={titre} className="carte-vivante rounded-3xl border border-transparent bg-fond-doux p-6">
                <h3 className="font-medium">{titre}</h3>
                <p className="mt-1 text-sm leading-relaxed text-doux">{texte}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Tarifs */}
      <section id="tarifs" className="oblique scroll-mt-20 bg-fond-doux">
        <div className="revele mx-auto max-w-6xl px-4 py-28 sm:px-6">
          <Intitule
            sur="Tarifs"
            titre="Vous payez ce que l'équipe consomme"
            texte="Pas d'abonnement. Le prix d'une mission dépend du modèle choisi : de quelques centimes à quelques dizaines de centimes."
          />
          <div className="mt-10 grid gap-4 lg:grid-cols-3">
            <Offre
              nom="Démo gratuite"
              prix="0 €"
              detail="Pour découvrir"
              points={["Toute l'interface", "Livrables d'exemple", "Sans carte bancaire"]}
              action="Essayer la démo"
              onAction={commencer}
            />
            <Offre
              nom="Crédits prépayés"
              prix={packs.length ? `dès ${packs[0]} €` : "à la carte"}
              detail="Par modèle, sans engagement"
              points={["Rechargez quand vous voulez", "Bascule automatique sur un modèle qui a du crédit", "Facture pour chaque recharge"]}
              action="Créer mon espace"
              onAction={commencer}
              miseEnAvant
            />
            <Offre
              nom="Facturation mensuelle"
              prix="à l'usage"
              detail="Carte ou prélèvement SEPA"
              points={["Une facture avec TVA chaque mois", "Alertes de budget", "Idéal au-delà de 100 € par mois"]}
              action="Faire l'audit"
              onAction={ouvrirAudit}
            />
          </div>
          {fournisseurs.length > 0 && (
            <p className="mt-6 text-sm text-doux">
              Prix indicatif d'une mission :{" "}
              {fournisseurs
                .slice()
                .sort((a, b) => a.cout_mission_eur - b.cout_mission_eur)
                .map((f) => `${f.nom} ${eur(f.cout_mission_eur, f.cout_mission_eur < 0.1 ? 3 : 2)}`)
                .join(" · ")}
              .
            </p>
          )}
        </div>
      </section>

      {/* Appel final */}
      <section className="revele mx-auto max-w-6xl px-4 py-20 sm:px-6">
        <div className="relative overflow-hidden rounded-[2.5rem] bg-[linear-gradient(135deg,#0842a0_0%,#0b57d0_45%,#0891b2_100%)] px-6 py-14 text-center text-white shadow-[0_30px_70px_-30px_rgba(11,87,208,0.7)] sm:px-12">
          <div aria-hidden className="pointer-events-none absolute -top-24 -left-16 h-64 w-64 rounded-full border-[28px] border-white/10" />
          <div aria-hidden className="pointer-events-none absolute -right-10 -bottom-28 h-72 w-72 rounded-full bg-white/10 blur-2xl" />
          <div aria-hidden className="pointer-events-none absolute top-8 right-[18%] h-10 w-10 rotate-12 rounded-xl bg-white/15" />
          <h2 className="relative text-3xl font-semibold sm:text-4xl">Quel modèle pour votre entreprise ?</h2>
          <p className="relative mx-auto mt-3 max-w-xl text-white/80">
            Quatre questions, une recommandation : le modèle, le crédit à prendre, et les précautions RGPD pour votre
            activité.
          </p>
          <div className="relative mt-8 flex flex-wrap justify-center gap-3">
            <button onClick={ouvrirAudit} className="rounded-full bg-white px-6 py-3 text-[15px] font-medium text-accent-fort shadow-lg transition-all hover:-translate-y-px hover:bg-accent-doux">
              Faire l'audit gratuit
            </button>
            <button onClick={commencer} className="rounded-full border border-white/40 px-6 py-3 text-[15px] font-medium text-white hover:bg-white/10">
              Commencer
            </button>
          </div>
        </div>
      </section>
    </>
  );
}

/** Une mission qui se déroule : la promesse du produit, montrée plutôt que décrite. */
function ApercuMission() {
  const etapes = [
    { qui: "Claire", quoi: "confie la mission à Inès, réseaux sociaux" },
    { qui: "Inès", quoi: "rédige trois posts LinkedIn" },
    { qui: "Relecture", quoi: "vérifie le ton et les faits" },
  ];
  return (
    <div aria-hidden className="relative mx-auto w-full max-w-[480px]">
      <div className="rounded-[2rem] border border-white/70 bg-fond/90 p-5 shadow-[0_30px_70px_-28px_rgba(11,87,208,0.45)] ring-1 ring-black/5 backdrop-blur">
        <div className="rounded-2xl bg-fond-doux px-4 py-3 text-sm">
          Trois posts LinkedIn pour lancer notre offre de rentrée
        </div>
        <ul className="mt-4 flex flex-col gap-2.5">
          {etapes.map((e, i) => (
            <li key={e.qui} className="apparition flex items-center gap-3 text-sm" style={{ animationDelay: `${0.4 + i * 0.7}s` }}>
              <span className="flex h-6 w-6 items-center justify-center rounded-full bg-succes/12 text-succes">
                <Coche />
              </span>
              <span>
                <span className="font-medium">{e.qui}</span> <span className="text-doux">{e.quoi}</span>
              </span>
            </li>
          ))}
        </ul>
        <div className="apparition mt-4 rounded-2xl border border-bordure p-4" style={{ animationDelay: "2.6s" }}>
          <p className="text-xs font-medium tracking-wide text-accent uppercase">Prêt à valider</p>
          <p className="mt-2 text-sm leading-relaxed">
            La rentrée, c'est le bon moment pour faire le point sur votre visibilité. Cette année, on vous accompagne…
          </p>
          <div className="mt-3 flex gap-2">
            <span className="rounded-full bg-accent px-3 py-1.5 text-xs font-medium text-white">Approuver</span>
            <span className="rounded-full border border-bordure px-3 py-1.5 text-xs">Programmer lundi 9 h</span>
          </div>
        </div>
      </div>
      <div className="apparition absolute -right-2 -bottom-5 flex items-center gap-3 rounded-2xl border border-bordure bg-fond px-4 py-3 shadow-lg sm:-right-6" style={{ animationDelay: "3.4s" }}>
        <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#0a66c2] text-xs font-bold text-white">in</span>
        <div className="text-xs">
          <p className="font-medium">Publié sur LinkedIn</p>
          <p className="text-doux">lundi 9:00 · 3 posts</p>
        </div>
      </div>
    </div>
  );
}

const NIVEAUX: Record<NiveauRgpd, { libelle: string; classe: string }> = {
  fort: { libelle: "Traitement en Europe possible", classe: "bg-succes/12 text-succes" },
  encadre: { libelle: "Transfert hors UE encadré", classe: "bg-attente/12 text-[#9a5800]" },
  risque: { libelle: "Déconseillé avec des données personnelles", classe: "bg-erreur/10 text-erreur" },
};

function Badge({ niveau }: { niveau: NiveauRgpd }) {
  return (
    <span className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium ${NIVEAUX[niveau].classe}`}>
      {NIVEAUX[niveau].libelle}
    </span>
  );
}

function TableauRgpd({ fournisseurs }: { fournisseurs: FournisseurAudit[] }) {
  if (!fournisseurs.length) return <div className="mt-10 h-64 animate-pulse rounded-2xl bg-fond-doux" />;
  return (
    <div className="mt-10 grid gap-4 md:grid-cols-2">
      {fournisseurs.map((f, i) => (
        <article
          key={f.cle}
          className={`carte-vivante flex flex-col rounded-3xl border p-6 ${i === 0 ? "border-accent/40 bg-[linear-gradient(160deg,rgba(211,227,253,0.55),rgba(255,255,255,0)_60%)]" : "border-bordure bg-fond"}`}
        >
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h3 className="text-lg font-medium">{f.nom}</h3>
              <p className="text-xs text-doux">{f.editeur}</p>
            </div>
            <Badge niveau={f.rgpd} />
          </div>
          <p className="mt-3 text-sm leading-relaxed">{f.resume}</p>
          <dl className="mt-4 grid gap-2 text-sm">
            <div>
              <dt className="text-xs text-doux">Où sont traitées les données</dt>
              <dd>{f.hebergement}</dd>
            </div>
            <div>
              <dt className="text-xs text-doux">Entraînement des modèles</dt>
              <dd>{f.entrainement}</dd>
            </div>
          </dl>
        </article>
      ))}
      <p className="text-xs leading-relaxed text-doux md:col-span-2">
        Informations publiées par chaque fournisseur, vérifiées en novembre 2026. Elles ne remplacent pas la lecture de
        leur contrat de traitement des données (DPA), à conserver dans votre registre des traitements.
      </p>
    </div>
  );
}

function Offre({
  nom,
  prix,
  detail,
  points,
  action,
  onAction,
  miseEnAvant = false,
}: {
  nom: string;
  prix: string;
  detail: string;
  points: string[];
  action: string;
  onAction: () => void;
  miseEnAvant?: boolean;
}) {
  return (
    <article className={`carte-vivante relative flex flex-col rounded-3xl border bg-fond p-7 ${miseEnAvant ? "border-accent shadow-[0_16px_40px_-20px_rgba(11,87,208,0.45)]" : "border-bordure"}`}>
      {miseEnAvant && (
        <span className="absolute -top-3 left-7 rounded-full bg-[linear-gradient(135deg,#0b57d0,#06b6d4)] px-3 py-1 text-xs font-medium text-white shadow-md">
          Le plus choisi
        </span>
      )}
      <h3 className="font-medium">{nom}</h3>
      <p className="mt-3 text-3xl font-semibold tracking-[-0.035em]">{prix}</p>
      <p className="text-sm text-doux">{detail}</p>
      <ul className="mt-6 flex flex-1 flex-col gap-2.5 text-sm">
        {points.map((p) => (
          <li key={p} className="flex items-start gap-2">
            <span className="mt-0.5 text-accent">
              <Coche />
            </span>
            {p}
          </li>
        ))}
      </ul>
      <button onClick={onAction} className={`${miseEnAvant ? boutonPrincipal : boutonSecondaire} mt-7 w-full justify-center py-2.5`}>
        {action}
      </button>
    </article>
  );
}

function Intitule({ sur, titre, texte }: { sur: string; titre: string; texte: string }) {
  return (
    <div className="max-w-2xl">
      <p className="inline-flex rounded-full bg-accent-doux/70 px-3 py-1 text-xs font-medium text-accent-fort">{sur}</p>
      <h2 className="mt-4 text-3xl font-semibold sm:text-[42px] sm:leading-[1.1]">{titre}</h2>
      <p className="mt-3 leading-relaxed text-doux">{texte}</p>
    </div>
  );
}

function Coche() {
  return (
    <svg aria-hidden viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
      <path d="m5 12.5 4.5 4.5L19 7.5" />
    </svg>
  );
}

/* ------------------------------------------------------------------ */
/* Audit                                                                */
/* ------------------------------------------------------------------ */

const DONNEES: { cle: DemandeAudit["donnees"]; titre: string; texte: string }[] = [
  { cle: "aucune", titre: "Contenus publics", texte: "Articles, posts, publicités : rien sur vos clients." },
  { cle: "clients", titre: "Données de clients", texte: "Noms, e-mails, avis, messages reçus sur vos réseaux." },
  { cle: "sensibles", titre: "Données sensibles", texte: "Santé, juridique, RH, finances, mineurs." },
];
const PRIORITES: { cle: DemandeAudit["priorite"]; titre: string }[] = [
  { cle: "souverainete", titre: "Protection des données" },
  { cle: "qualite", titre: "Qualité des textes" },
  { cle: "cout", titre: "Coût le plus bas" },
];

function Audit({ commencer }: { commencer: () => void }) {
  const [demande, setDemande] = useState<DemandeAudit>({
    activite: "",
    missions_par_mois: 20,
    donnees: "clients",
    priorite: "souverainete",
    precisions: "",
  });
  const conseil = useMutation({ mutationFn: api.audit });
  const changer = <K extends keyof DemandeAudit>(cle: K, valeur: DemandeAudit[K]) =>
    setDemande((d) => ({ ...d, [cle]: valeur }));
  const champ =
    "w-full rounded-xl border border-bordure bg-fond px-4 py-3 text-[15px] outline-none transition-colors placeholder:text-doux/70 focus:border-accent focus:ring-2 focus:ring-accent/15";

  return (
    <section className="relative isolate mx-auto max-w-6xl px-4 pt-12 pb-20 sm:px-6">
      <div aria-hidden className="pointer-events-none absolute inset-x-0 -top-16 -z-10 h-80 overflow-hidden">
        <div className="trame absolute inset-0" />
        <div className="halo -top-20 right-[10%] h-72 w-72 bg-[#93c5fd]/45" />
      </div>
      <Intitule
        sur="Audit gratuit"
        titre="Quel modèle et quel crédit choisir ?"
        texte="Répondez à quatre questions : nous vous recommandons le modèle d'IA adapté à votre activité, le crédit à prendre et les précautions RGPD. Sans inscription."
      />
      <div className="mt-10 grid items-start gap-8 lg:grid-cols-[1fr_1fr]">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            conseil.mutate(demande);
          }}
          className="flex flex-col gap-7 rounded-[2rem] border border-bordure bg-fond p-6 shadow-[0_20px_50px_-30px_rgba(15,23,42,0.25)] sm:p-8"
        >
          <label className="flex flex-col gap-2 text-sm font-medium">
            1. Votre activité
            <input
              value={demande.activite}
              onChange={(e) => changer("activite", e.target.value)}
              placeholder="Cabinet d'expertise comptable, boulangerie, agence immobilière…"
              maxLength={200}
              className={champ}
            />
          </label>

          <fieldset>
            <legend className="text-sm font-medium">
              2. Missions par mois : <span className="text-accent">{demande.missions_par_mois}</span>
            </legend>
            <input
              type="range"
              min={5}
              max={500}
              step={5}
              value={demande.missions_par_mois}
              onChange={(e) => changer("missions_par_mois", Number(e.target.value))}
              aria-label="Nombre de missions par mois"
              className="mt-3 w-full accent-[var(--accent)]"
            />
            <div className="mt-1 flex justify-between text-xs text-doux">
              <span>5</span>
              <span>Une par jour ouvré ≈ 20</span>
              <span>500</span>
            </div>
          </fieldset>

          <fieldset>
            <legend className="text-sm font-medium">3. Les données que l'équipe manipulera</legend>
            <div className="mt-3 grid gap-2 sm:grid-cols-3">
              {DONNEES.map((d) => (
                <label
                  key={d.cle}
                  className={`cursor-pointer rounded-2xl border p-4 transition-colors has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-accent/40 ${
                    demande.donnees === d.cle ? "border-accent bg-accent-doux/40" : "border-bordure hover:bg-fond-doux"
                  }`}
                >
                  <input type="radio" name="donnees" value={d.cle} aria-label={d.titre} className="sr-only" checked={demande.donnees === d.cle} onChange={() => changer("donnees", d.cle)} />
                  <span className="block text-sm font-medium">{d.titre}</span>
                  <span className="mt-1 block text-xs leading-relaxed text-doux">{d.texte}</span>
                </label>
              ))}
            </div>
          </fieldset>

          <fieldset>
            <legend className="text-sm font-medium">4. Ce qui compte le plus pour vous</legend>
            <div className="mt-3 flex flex-wrap gap-2">
              {PRIORITES.map((p) => (
                <label
                  key={p.cle}
                  className={`cursor-pointer rounded-full border px-4 py-2 text-sm transition-colors has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-accent/40 ${
                    demande.priorite === p.cle ? "border-accent bg-accent text-white" : "border-bordure hover:bg-fond-doux"
                  }`}
                >
                  <input type="radio" name="priorite" value={p.cle} aria-label={p.titre} className="sr-only" checked={demande.priorite === p.cle} onChange={() => changer("priorite", p.cle)} />
                  {p.titre}
                </label>
              ))}
            </div>
          </fieldset>

          <label className="flex flex-col gap-2 text-sm font-medium">
            Précisions <span className="font-normal text-doux">(facultatif)</span>
            <textarea
              value={demande.precisions}
              onChange={(e) => changer("precisions", e.target.value)}
              rows={3}
              maxLength={2000}
              placeholder="Ex. : nous répondons aux avis Google de nos patients, nous préparons une campagne de recrutement…"
              className={champ}
            />
          </label>

          <button type="submit" disabled={conseil.isPending} className={`${boutonPrincipal} w-full justify-center py-3 disabled:opacity-60`}>
            {conseil.isPending ? "Analyse…" : "Obtenir ma recommandation"}
          </button>
          {conseil.isError && (
            <p role="alert" className="text-sm text-erreur">
              {conseil.error.message}
            </p>
          )}
        </form>

        <div aria-live="polite" className="lg:sticky lg:top-24">
          {conseil.data ? (
            <Recommandation conseil={conseil.data} missions={demande.missions_par_mois} commencer={commencer} />
          ) : (
            <div className="relative overflow-hidden rounded-[2rem] bg-fond-doux p-8">
              <div aria-hidden className="pointer-events-none absolute -right-12 -bottom-12 h-44 w-44 rounded-full bg-[radial-gradient(circle,#d3e3fd,transparent_70%)]" />
              <p className="text-sm font-medium">Ce que vous obtiendrez</p>
              <ul className="mt-4 flex flex-col gap-3 text-sm text-doux">
                {[
                  "Le modèle d'IA recommandé pour votre activité, et celui qui prend le relais",
                  "Son niveau de protection des données au regard du RGPD",
                  "Votre budget mensuel estimé et le crédit à prendre",
                  "Les précautions à prendre si vous manipulez des données de clients",
                ].map((t) => (
                  <li key={t} className="flex items-start gap-2">
                    <span className="mt-0.5 text-accent">
                      <Coche />
                    </span>
                    {t}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

function Recommandation({ conseil, missions, commencer }: { conseil: Conseil; missions: number; commencer: () => void }) {
  const { principal: p, secours: s } = conseil;
  return (
    <article className="entree-page rounded-[2rem] border border-accent/40 bg-fond p-6 shadow-[0_24px_60px_-28px_rgba(11,87,208,0.4)] sm:p-8">
      <p className="text-sm font-medium text-accent">Notre recommandation</p>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-3xl font-medium tracking-tight">{p.nom}</h2>
        <Badge niveau={p.rgpd} />
      </div>
      <p className="text-sm text-doux">
        {p.editeur} · modèle {p.modele}
      </p>
      <ul className="mt-5 flex flex-col gap-2.5 text-sm leading-relaxed">
        {conseil.pourquoi.map((t) => (
          <li key={t} className="flex items-start gap-2">
            <span className="mt-0.5 text-accent">
              <Coche />
            </span>
            {t}
          </li>
        ))}
      </ul>

      <div className="mt-6 grid gap-3 sm:grid-cols-2">
        <div className="rounded-2xl bg-fond-doux p-4">
          <p className="text-xs text-doux">Budget estimé</p>
          <p className="mt-1 text-2xl font-medium">{eur(conseil.budget_mensuel_eur)}</p>
          <p className="text-xs text-doux">
            par mois, pour {missions} missions ({eur(p.cout_mission_eur, p.cout_mission_eur < 0.1 ? 3 : 2)} chacune)
          </p>
        </div>
        <div className="rounded-2xl bg-fond-doux p-4">
          <p className="text-xs text-doux">Formule conseillée</p>
          <p className="mt-1 text-2xl font-medium">{conseil.pack_eur ? `Crédit de ${conseil.pack_eur} €` : "Mensuelle"}</p>
          <p className="text-xs text-doux">{s ? `Relais : ${s.nom}` : "Sans relais"}</p>
        </div>
      </div>
      <p className="mt-4 text-sm leading-relaxed text-doux">{conseil.formule}</p>

      {conseil.vigilance.length > 0 && (
        <div className="mt-5 rounded-2xl border border-attente/30 bg-attente/8 p-4">
          <p className="text-sm font-medium">Points de vigilance RGPD</p>
          <ul className="mt-2 flex list-disc flex-col gap-1.5 pl-5 text-sm leading-relaxed text-doux">
            {conseil.vigilance.map((v) => (
              <li key={v}>{v}</li>
            ))}
          </ul>
        </div>
      )}

      <p className="mt-5 text-xs text-doux">
        Où sont traitées les données : {p.hebergement}
      </p>
      <button onClick={commencer} className={`${boutonPrincipal} mt-6 w-full justify-center py-3`}>
        Créer mon espace avec {p.nom}
      </button>
    </article>
  );
}

/* ------------------------------------------------------------------ */

function PiedDePage({ allerA, ouvrirAudit }: { allerA: (s: string) => void; ouvrirAudit: () => void }) {
  return (
    <footer className="border-t border-bordure">
      <div className="mx-auto flex max-w-6xl flex-col gap-6 px-4 py-10 text-sm text-doux sm:flex-row sm:items-center sm:justify-between sm:px-6">
        <div className="flex items-center gap-2 text-texte">
          <Logo />
          <span className="font-medium">Simplmarket</span>
          <span className="text-doux">· Agence marketing IA</span>
        </div>
        <nav aria-label="Pied de page" className="flex flex-wrap gap-x-5 gap-y-2">
          <button onClick={() => allerA("produit")} className="hover:text-texte">Produit</button>
          <button onClick={ouvrirAudit} className="hover:text-texte">Audit gratuit</button>
          <button onClick={() => allerA("tarifs")} className="hover:text-texte">Tarifs</button>
          <button onClick={() => allerA("rgpd")} className="hover:text-texte">RGPD</button>
        </nav>
      </div>
    </footer>
  );
}
