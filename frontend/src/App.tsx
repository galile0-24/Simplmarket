import { useEffect, useRef, useState } from "react";
import type React from "react";
import { type QueryClient, useQuery, useQueryClient } from "@tanstack/react-query";
import { EVENEMENT_DECONNECTE, api, type Job, type Moi } from "./api";
import Vitrine from "./Vitrine";
import Accueil from "./Accueil";
import Boite from "./Boite";
import Connexions from "./Connexions";
import { type RetourPaiement } from "./Facturation";
import Abonnement, { useAbonnement } from "./Abonnement";
import ProfilMarque from "./ProfilMarque";
import Supervision from "./Supervision";
import TableauDeBord from "./TableauDeBord";
import { BullePropositions, TiroirPropositions } from "./Propositions";
import { FournisseurJoueurs, Logo, useJoueurs, useTheme, type Role } from "./ui";

type Onglet = "accueil" | "messages" | "tableau" | "marque" | "connexions" | "facturation" | "avance";

const ONGLETS: { cle: Onglet; libelle: string }[] = [
  { cle: "accueil", libelle: "Accueil" },
  { cle: "messages", libelle: "Messages" },
  { cle: "tableau", libelle: "Tableau de bord" },
  { cle: "marque", libelle: "Votre entreprise" },
  { cle: "connexions", libelle: "Connecteurs" },
  { cle: "facturation", libelle: "Budget" },
  // Supervision des workers et test de charge : réservés aux réglages avancés.
  { cle: "avance", libelle: "Avancé" },
];

/** Porte d'entrée : l'appli ne s'affiche qu'à un client connecté, et uniquement avec ses données. */
/** Oublie les données du compte affiché (tout le cache sauf l'état de connexion), puis pose le nouvel état. */
function changerDeCompte(client: QueryClient, moi: Moi | null) {
  client.removeQueries({ predicate: (q) => q.queryKey[0] !== "moi" });
  client.setQueryData(["moi"], moi);
}

export default function App() {
  const client = useQueryClient();
  const moi = useQuery({
    queryKey: ["moi"],
    queryFn: api.moi,
    retry: false,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
  });

  useEffect(() => {
    // Session expirée ou fermée ailleurs : on oublie tout ce qui était affiché et on revient à l'écran d'accès.
    const deconnecte = () => changerDeCompte(client, null);
    window.addEventListener(EVENEMENT_DECONNECTE, deconnecte);
    return () => window.removeEventListener(EVENEMENT_DECONNECTE, deconnecte);
  }, [client]);

  useEffect(() => {
    // Connexion Google, Microsoft ou Apple réussie : la session est ouverte, on nettoie l'adresse.
    if (moi.data && new URLSearchParams(window.location.search).get("connexion") === "ok") {
      window.history.replaceState(null, "", window.location.pathname);
    }
  }, [moi.data]);

  if (moi.isPending) return <div className="min-h-dvh bg-fond" aria-busy="true" />;
  if (!moi.data) {
    return (
      <Vitrine
        // Rien du compte précédent ne doit rester en cache.
        onConnecte={(m: Moi) => {
          changerDeCompte(client, m);
          window.history.replaceState(null, "", window.location.pathname + window.location.search);
        }}
      />
    );
  }
  return (
    <div className="entree-page">
      <Application />
    </div>
  );
}

function Application() {
  // Retour de la connexion Google (?google=ok|refus|erreur) : on ouvre l'onglet Connecteurs et on nettoie l'URL.
  const [retourGoogle] = useState(() => {
    const valeur = new URLSearchParams(window.location.search).get("google");
    if (valeur) window.history.replaceState(null, "", window.location.pathname);
    return valeur;
  });
  // Retour de la connexion Meta ou LinkedIn (?reseau=ok|refus|erreur&plateforme=meta|linkedin).
  const [retourReseau] = useState(() => {
    const params = new URLSearchParams(window.location.search);
    const valeur = params.get("reseau");
    if (valeur) window.history.replaceState(null, "", window.location.pathname);
    return valeur ? { plateforme: params.get("plateforme") ?? "", valeur } : null;
  });
  // Retour des pages Stripe : recharge (?recharge=ok|annulee) ou moyen de paiement (?paiement=ok|annule).
  const [retourPaiement] = useState<RetourPaiement | null>(() => {
    const params = new URLSearchParams(window.location.search);
    const recharge = params.get("recharge");
    const moyen = params.get("paiement");
    if (recharge || moyen) window.history.replaceState(null, "", window.location.pathname);
    if (recharge) return { type: "recharge", statut: recharge, session: params.get("session_id") };
    return moyen ? { type: "moyen", statut: moyen, session: params.get("session_id") } : null;
  });
  const [onglet, setOnglet] = useState<Onglet>(
    retourPaiement ? "facturation" : retourGoogle || retourReseau ? "connexions" : "accueil",
  );
  useEffect(() => {
    const ouvrir = () => setOnglet("connexions");
    window.addEventListener("simplmarket:connecteurs", ouvrir);
    return () => window.removeEventListener("simplmarket:connecteurs", ouvrir);
  }, []);
  const info = useQuery({ queryKey: ["info"], queryFn: api.info });
  // Pastille sur l'onglet Budget : 80 % de la part IA du mois utilisés.
  const abonnement = useAbonnement();
  const alerteCredits = (abonnement.data?.ia.pourcentage ?? 0) >= 80;

  return (
    <FournisseurJoueurs>
      <Coquille
        onglet={onglet}
        setOnglet={setOnglet}
        modeDemo={info.data?.generateur === "simule"}
        alerteFacturation={alerteCredits}
      >
        {(ouvrir) => (
          <>
            {onglet === "accueil" && <Accueil onProfil={() => setOnglet("marque")} ouvrir={ouvrir} />}
            {onglet === "messages" && <Boite />}
            {onglet === "tableau" && <TableauDeBord />}
            {onglet === "marque" && <ProfilMarque />}
            {onglet === "connexions" && <Connexions retourGoogle={retourGoogle} retourReseau={retourReseau} />}
            {onglet === "facturation" && <Abonnement />}
            {onglet === "avance" && <Supervision />}
          </>
        )}
      </Coquille>
    </FournisseurJoueurs>
  );
}

/* ------------------------------------------------------------------ */
/* Coquille : barre latérale repliable, à la manière d'un assistant     */
/* ------------------------------------------------------------------ */

const ICONES: Record<Onglet, string> = {
  accueil: "M4 11.5 12 5l8 6.5V19a1 1 0 0 1-1 1h-4.5v-5.5h-5V20H5a1 1 0 0 1-1-1z",
  messages: "M4.5 6.5h15v9.5h-9l-4 3.5V16h-2z",
  tableau: "M5 19V11M10 19V5M15 19v-6M20 19V8",
  marque: "M4 20V8l8-4 8 4v12M9 20v-5h6v5M4 20h16",
  connexions: "M9.5 14.5l5-5M8 11l-2 2a3.5 3.5 0 0 0 5 5l2-2M16 13l2-2a3.5 3.5 0 0 0-5-5l-2 2",
  facturation: "M3.5 6.5h17v11h-17zM3.5 10h17M7 14.5h3",
  avance: "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM19.4 13.5l1.6 1-2 3.4-1.8-.7a7 7 0 0 1-2 1.2l-.3 1.9h-4l-.3-1.9a7 7 0 0 1-2-1.2l-1.8.7-2-3.4 1.6-1a7 7 0 0 1 0-3l-1.6-1 2-3.4 1.8.7a7 7 0 0 1 2-1.2l.3-1.9h4l.3 1.9a7 7 0 0 1 2 1.2l1.8-.7 2 3.4-1.6 1a7 7 0 0 1 0 3z",
};

function Icone({ d, className = "h-5 w-5" }: { d: string; className?: string }) {
  return (
    <svg aria-hidden viewBox="0 0 24 24" className={`${className} shrink-0`} fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
      <path d={d} />
    </svg>
  );
}

export type Ouverture = { role: Role; fois: number; proposition?: string } | null;

function Coquille({
  onglet,
  setOnglet,
  modeDemo,
  alerteFacturation,
  children,
}: {
  onglet: Onglet;
  setOnglet: (o: Onglet) => void;
  modeDemo: boolean;
  alerteFacturation: boolean;
  children: (ouvrir: Ouverture) => React.ReactNode;
}) {
  // Ordinateur : barre dépliée ou réduite aux icônes. Mobile : tiroir par-dessus la page.
  const [depliee, setDepliee] = useState(() => {
    try {
      return localStorage.getItem("barre") !== "reduite";
    } catch {
      return true;
    }
  });
  const [tiroir, setTiroir] = useState(false);
  const [ouvrir, setOuvrir] = useState<Ouverture>(null);
  const [propositions, setPropositions] = useState(false);
  const { profil } = useTheme();
  // Une proposition choisie dans le panneau ouvre la fiche de l'expert concerné, proposition dépliée.
  useEffect(() => {
    const ouvrirProposition = (e: Event) => {
      const { role, id } = (e as CustomEvent<{ role: Role; id: string }>).detail;
      setOnglet("accueil");
      setTiroir(false);
      setOuvrir({ role, fois: Date.now(), proposition: id });
    };
    window.addEventListener("simplmarket:proposition", ouvrirProposition);
    return () => window.removeEventListener("simplmarket:proposition", ouvrirProposition);
  }, [setOnglet]);
  const joueurs = useJoueurs();
  const recents = useQuery({
    queryKey: ["jobs"],
    queryFn: api.jobs,
    select: (jobs: Job[]) => jobs.filter((j) => j.origine === "chat").slice(0, 8),
  });

  const basculer = () => {
    const suivant = !depliee;
    setDepliee(suivant);
    try {
      localStorage.setItem("barre", suivant ? "depliee" : "reduite");
    } catch {
      /* stockage indisponible : le choix vaut pour cette visite */
    }
  };
  const aller = (o: Onglet) => {
    setOnglet(o);
    setTiroir(false);
  };
  const nouvelleMission = () => {
    aller("accueil");
    setOuvrir(null);
    requestAnimationFrame(() => document.getElementById("besoin")?.focus());
  };
  const large = depliee || tiroir;
  const initiale = (profil.nom || "S").trim().charAt(0).toUpperCase();

  const barre = (
    <nav aria-label="Navigation principale" className="flex h-full flex-col gap-1 px-3 py-3">
      <div className="flex items-center gap-2 pb-3">
        <button
          onClick={tiroir ? () => setTiroir(false) : basculer}
          aria-label={tiroir ? "Fermer le menu" : depliee ? "Réduire le menu" : "Déplier le menu"}
          aria-expanded={large}
          className="flex h-10 w-10 items-center justify-center rounded-full text-doux hover:bg-fond-survol hover:text-texte"
        >
          <Icone d="M4 7h16M4 12h16M4 17h16" />
        </button>
      </div>
      <BullePropositions large={large} onOuvrir={() => (setTiroir(false), setPropositions(true))} />
      <button
        onClick={nouvelleMission}
        title="Nouvelle mission"
        className={`mb-3 flex h-11 items-center gap-3 rounded-full bg-fond-survol text-sm font-medium text-texte transition-colors hover:bg-accent-doux ${
          large ? "px-4" : "w-11 justify-center"
        }`}
      >
        <Icone d="M12 5v14M5 12h14" />
        {large && "Nouvelle mission"}
      </button>
      {ONGLETS.filter((o) => o.cle !== "avance").map((o) => (
        <BoutonNav key={o.cle} o={o} actif={onglet === o.cle} large={large} aller={aller}
          pastille={o.cle === "facturation" && alerteFacturation} />
      ))}

      {large && !!recents.data?.length && (
        <div className="mt-5 min-h-0 flex-1 overflow-y-auto">
          <p className="px-4 pb-1.5 text-xs font-medium text-doux">Récents</p>
          <ul>
            {recents.data.map((j) => (
              <li key={j.id}>
                <button
                  onClick={() => {
                    aller("accueil");
                    setOuvrir({ role: j.agent === "auto" ? "auto" : j.agent, fois: Date.now() });
                  }}
                  title={`${j.demande} · ${joueurs[j.agent].nom}`}
                  className="flex h-9 w-full items-center rounded-full px-4 text-left text-[13px] text-texte hover:bg-fond-survol"
                >
                  <span className="truncate">{j.demande}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="mt-auto space-y-1 pt-3">
        <BoutonNav o={ONGLETS[ONGLETS.length - 1]} actif={onglet === "avance"} large={large} aller={aller} />
        {large && (
          <p className="px-4 pt-2 text-xs text-doux">
            {modeDemo ? "Démo gratuite · livrables d'exemple" : "Mode réel"}
          </p>
        )}
      </div>
    </nav>
  );

  return (
    <div className="flex h-dvh bg-fond">
      {/* Ordinateur */}
      <aside className={`hidden shrink-0 bg-fond-doux transition-[width] duration-200 md:block ${depliee ? "w-72" : "w-[72px]"}`}>
        {barre}
      </aside>
      {/* Mobile : tiroir */}
      {tiroir && (
        <div className="fixed inset-0 z-40 md:hidden" role="dialog" aria-modal="true" aria-label="Menu">
          <button aria-label="Fermer le menu" className="absolute inset-0 bg-black/30" onClick={() => setTiroir(false)} />
          <aside className="absolute inset-y-0 left-0 w-72 max-w-[85vw] bg-fond-doux shadow-xl">{barre}</aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-16 shrink-0 items-center gap-2 px-3 sm:px-5">
          <button
            onClick={() => setTiroir(true)}
            aria-label="Ouvrir le menu"
            className="flex h-10 w-10 items-center justify-center rounded-full text-doux hover:bg-fond-survol md:hidden"
          >
            <Icone d="M4 7h16M4 12h16M4 17h16" />
          </button>
          <button onClick={() => aller("accueil")} className="flex items-center gap-2 rounded-full px-2 py-1.5 text-lg hover:bg-fond-doux">
            <Logo />
          </button>
          {modeDemo && (
            <span className="hidden rounded-full bg-fond-doux px-3 py-1 text-xs text-doux sm:inline">Démo gratuite</span>
          )}
          <MenuCompte initiale={initiale} logo={profil.logo_version} onEntreprise={() => aller("marque")} />
        </header>
        {/* Chaque onglet entre en fondu : la clé relance l'animation à chaque changement. */}
        <div key={onglet} className="entree-page flex min-h-0 flex-1">{children(ouvrir)}</div>
      </div>
      {propositions && <TiroirPropositions onFermer={() => setPropositions(false)} />}
    </div>
  );
}

function BoutonNav({
  o,
  actif,
  large,
  aller,
  pastille,
}: {
  o: { cle: Onglet; libelle: string };
  actif: boolean;
  large: boolean;
  aller: (o: Onglet) => void;
  pastille?: boolean;
}) {
  return (
    <button
      onClick={() => aller(o.cle)}
      aria-current={actif ? "page" : undefined}
      title={large ? undefined : o.libelle}
      className={`relative flex h-10 items-center gap-3 rounded-full text-sm transition-colors ${large ? "px-4" : "w-11 justify-center"} ${
        actif ? "bg-accent-doux font-medium text-accent-fort" : "text-texte hover:bg-fond-survol"
      }`}
    >
      <Icone d={ICONES[o.cle]} />
      {large ? o.libelle : <span className="sr-only">{o.libelle}</span>}
      {pastille && (
        <>
          <span aria-hidden className={`h-2 w-2 rounded-full bg-erreur ${large ? "ml-auto" : "absolute top-2 right-2"}`} />
          <span className="sr-only"> : plus de 80 % du budget IA utilisés ce mois-ci</span>
        </>
      )}
    </button>
  );
}

function MenuCompte({
  initiale,
  logo,
  onEntreprise,
}: {
  initiale: string;
  logo: string | null;
  onEntreprise: () => void;
}) {
  const client = useQueryClient();
  const moi = client.getQueryData<Moi>(["moi"]);
  const [ouvert, setOuvert] = useState(false);
  const [logoCasse, setLogoCasse] = useState<string | null>(null);
  const zone = useRef<HTMLDivElement>(null);
  const avecLogo = !!logo && logoCasse !== logo;

  useEffect(() => {
    if (!ouvert) return;
    const fermer = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !zone.current?.contains(e.target as Node)) setOuvert(false);
    };
    document.addEventListener("mousedown", fermer);
    document.addEventListener("keydown", fermer);
    return () => {
      document.removeEventListener("mousedown", fermer);
      document.removeEventListener("keydown", fermer);
    };
  }, [ouvert]);

  const deconnecter = async () => {
    try {
      await api.deconnexion();
    } finally {
      changerDeCompte(client, null);
    }
  };

  return (
    <div ref={zone} className="relative ml-auto">
      <button
        onClick={() => setOuvert((o) => !o)}
        aria-label="Votre compte"
        aria-expanded={ouvert}
        aria-haspopup="menu"
        className={`flex h-9 w-9 items-center justify-center overflow-hidden text-sm font-semibold ${
          // Un logo est souvent carré : un rond couperait ses coins.
          avecLogo ? "rounded-lg bg-white ring-1 ring-bordure" : "rounded-full bg-accent text-white"
        }`}
      >
        {avecLogo ? (
          <img src={`/api/marque/logo?v=${logo}`} alt="" onError={() => setLogoCasse(logo)} className="h-full w-full object-contain" />
        ) : (
          initiale
        )}
      </button>
      {ouvert && (
        <div role="menu" className="fenetre-entree absolute right-0 z-30 mt-2 w-64 rounded-2xl border border-bordure bg-fond p-2 shadow-lg">
          <div className="px-3 py-2">
            <p className="truncate text-sm font-medium">{moi?.entreprise || "Votre entreprise"}</p>
            <p className="truncate text-xs text-doux">{moi?.email}</p>
          </div>
          <button
            role="menuitem"
            onClick={() => {
              setOuvert(false);
              onEntreprise();
            }}
            className="w-full rounded-xl px-3 py-2 text-left text-sm hover:bg-fond-survol"
          >
            Votre entreprise
          </button>
          <button role="menuitem" onClick={deconnecter} className="w-full rounded-xl px-3 py-2 text-left text-sm hover:bg-fond-survol">
            Se déconnecter
          </button>
        </div>
      )}
    </div>
  );
}
