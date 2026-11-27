import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type Moi } from "./api";
import { Logo, boutonPrincipal } from "./ui";

const champ =
  "w-full rounded-xl border border-bordure bg-fond px-4 py-3 text-[15px] outline-none transition-colors placeholder:text-doux/70 focus:border-accent focus:ring-2 focus:ring-accent/15";

type Etape = "email" | "connexion" | "inscription";

const FOURNISSEURS: Record<string, string> = { google: "Google", microsoft: "Microsoft", apple: "Apple" };
const MOTIFS: Record<string, string> = {
  annulee: "Connexion annulée.",
  erreur: "La connexion n'a pas abouti. Réessayez, ou utilisez votre adresse e-mail.",
  indisponible: "Ce mode de connexion n'est pas encore disponible.",
  adresse: "Ce compte ne nous a pas transmis d'adresse e-mail : utilisez votre adresse e-mail.",
  existant:
    "Un compte Simplmarket existe déjà avec cette adresse. Connectez-vous avec votre mot de passe : par sécurité, nous ne le relions pas automatiquement à ce compte.",
};

function LogoFournisseur({ cle }: { cle: string }) {
  if (cle === "google")
    return (
      <svg aria-hidden viewBox="0 0 24 24" className="h-5 w-5">
        <path fill="#4285F4" d="M22.6 12.2c0-.7-.1-1.4-.2-2H12v3.9h5.9a5 5 0 0 1-2.2 3.3v2.7h3.6c2.1-1.9 3.3-4.8 3.3-7.9z" />
        <path fill="#34A853" d="M12 23c3 0 5.5-1 7.3-2.7l-3.6-2.8c-1 .7-2.2 1.1-3.7 1.1-2.9 0-5.3-1.9-6.2-4.5H2.1v2.9A11 11 0 0 0 12 23z" />
        <path fill="#FBBC05" d="M5.8 14.1a6.6 6.6 0 0 1 0-4.2V7H2.1a11 11 0 0 0 0 10z" />
        <path fill="#EA4335" d="M12 5.4c1.6 0 3.1.6 4.2 1.7l3.2-3.2A11 11 0 0 0 2.1 7l3.7 2.9C6.7 7.3 9.1 5.4 12 5.4z" />
      </svg>
    );
  if (cle === "microsoft")
    return (
      <svg aria-hidden viewBox="0 0 24 24" className="h-5 w-5">
        <path fill="#F25022" d="M2 2h9.5v9.5H2z" />
        <path fill="#7FBA00" d="M12.5 2H22v9.5h-9.5z" />
        <path fill="#00A4EF" d="M2 12.5h9.5V22H2z" />
        <path fill="#FFB900" d="M12.5 12.5H22V22h-9.5z" />
      </svg>
    );
  return (
    <svg aria-hidden viewBox="0 0 24 24" className="h-5 w-5" fill="currentColor">
      <path d="M16.4 12.6c0-2.6 2.1-3.8 2.2-3.9-1.2-1.8-3.1-2-3.7-2-1.6-.2-3.1.9-3.9.9-.8 0-2-.9-3.4-.9-1.7 0-3.3 1-4.2 2.6-1.8 3.1-.5 7.7 1.3 10.2.9 1.2 1.9 2.6 3.2 2.6 1.3-.1 1.8-.8 3.3-.8 1.6 0 2 .8 3.4.8 1.4 0 2.3-1.3 3.1-2.5 1-1.4 1.4-2.8 1.4-2.9 0 0-2.7-1-2.7-4.1zM13.9 5c.7-.9 1.2-2 1.1-3.2-1 0-2.3.7-3 1.6-.7.8-1.3 2-1.1 3.1 1.1.1 2.3-.6 3-1.5z" />
    </svg>
  );
}

/**
 * Fenêtre d'accès ouverte par-dessus la vitrine : l'adresse e-mail d'abord, puis le mot de passe
 * (compte existant) ou la création de l'espace (nouvelle adresse).
 */
export default function FenetreAcces({
  intention,
  onFermer,
  onConnecte,
  retourExterne = null,
}: {
  // « inscription » : ouverte par « Commencer » ; « connexion » : par « Se connecter ».
  intention: "connexion" | "inscription";
  onFermer: () => void;
  onConnecte: (moi: Moi) => void;
  // Motif d'une connexion Google, Microsoft ou Apple qui n'a pas abouti (?connexion=…).
  retourExterne?: string | null;
}) {
  const info = useQuery({ queryKey: ["info"], queryFn: api.info, staleTime: 3_600_000 });
  const externes = info.data?.connexions_externes ?? [];
  const [etape, setEtape] = useState<Etape>("email");
  const [email, setEmail] = useState("");
  const [motDePasse, setMotDePasse] = useState("");
  const [entreprise, setEntreprise] = useState("");
  const [erreur, setErreur] = useState<string | null>(retourExterne ? (MOTIFS[retourExterne] ?? MOTIFS.erreur) : null);
  const [envoi, setEnvoi] = useState(false);
  const fenetre = useRef<HTMLDivElement>(null);

  // Échap ferme ; la page derrière ne défile plus ; le focus reste dans la fenêtre.
  useEffect(() => {
    const avant = document.activeElement as HTMLElement | null;
    document.body.style.overflow = "hidden";
    const clavier = (e: KeyboardEvent) => {
      if (e.key === "Escape") onFermer();
      if (e.key !== "Tab" || !fenetre.current) return;
      const focusables = fenetre.current.querySelectorAll<HTMLElement>("button, input, a[href]");
      const premier = focusables[0];
      const dernier = focusables[focusables.length - 1];
      if (e.shiftKey && document.activeElement === premier) {
        e.preventDefault();
        dernier.focus();
      } else if (!e.shiftKey && document.activeElement === dernier) {
        e.preventDefault();
        premier.focus();
      }
    };
    document.addEventListener("keydown", clavier);
    return () => {
      document.body.style.overflow = "";
      document.removeEventListener("keydown", clavier);
      avant?.focus();
    };
  }, [onFermer]);

  useEffect(() => {
    fenetre.current?.querySelector<HTMLInputElement>("input")?.focus();
  }, [etape]);

  const lancer = async (action: () => Promise<void>) => {
    setErreur(null);
    setEnvoi(true);
    try {
      await action();
    } catch (err) {
      setErreur(err instanceof Error ? err.message : "Une erreur est survenue. Réessayez.");
    } finally {
      setEnvoi(false);
    }
  };

  const envoyer = (e: React.FormEvent) => {
    e.preventDefault();
    if (etape === "email") {
      lancer(async () => setEtape((await api.etape(email)).suite));
    } else if (etape === "connexion") {
      lancer(async () => onConnecte(await api.connexion(email, motDePasse)));
    } else {
      lancer(async () => onConnecte(await api.inscription(email, motDePasse, entreprise)));
    }
  };

  const titres: Record<Etape, [string, string]> = {
    email:
      intention === "inscription"
        ? ["Créez votre espace", "Votre équipe marketing IA, prête en une minute."]
        : ["Connectez-vous", "Retrouvez vos missions, vos livrables et vos crédits."],
    connexion: ["Bon retour parmi nous", email],
    inscription: ["Créez votre espace", `Aucun compte n'existe encore pour ${email}.`],
  };

  return (
    <div
      className="fondu fixed inset-0 z-50 flex items-end justify-center bg-[#0b1220]/45 p-0 backdrop-blur-sm sm:items-center sm:p-4"
      onMouseDown={(e) => e.target === e.currentTarget && onFermer()}
    >
      <div
        ref={fenetre}
        role="dialog"
        aria-modal="true"
        aria-labelledby="titre-acces"
        className="fenetre-entree relative w-full max-w-[420px] rounded-t-3xl bg-fond p-6 shadow-2xl sm:rounded-3xl sm:p-8"
      >
        <button
          onClick={onFermer}
          aria-label="Fermer"
          className="absolute top-4 right-4 flex h-9 w-9 items-center justify-center rounded-full text-doux hover:bg-fond-survol hover:text-texte"
        >
          <svg aria-hidden viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
            <path d="M6 6l12 12M18 6 6 18" />
          </svg>
        </button>
        <Logo />
        <h2 id="titre-acces" className="mt-4 text-2xl font-medium tracking-tight">
          {titres[etape][0]}
        </h2>
        <p className="mt-1 text-sm break-words text-doux">{titres[etape][1]}</p>

        {etape === "email" && externes.length > 0 && (
          <div className="mt-6 flex flex-col gap-2.5">
            {externes.map((cle) => (
              <a
                key={cle}
                href={`/api/auth/externe/${cle}`}
                className="flex h-12 items-center justify-center gap-3 rounded-xl border border-bordure bg-fond text-[15px] font-medium transition-colors hover:bg-fond-survol"
              >
                <LogoFournisseur cle={cle} />
                Continuer avec {FOURNISSEURS[cle] ?? cle}
              </a>
            ))}
            <div className="mt-2 flex items-center gap-3 text-xs text-doux" aria-hidden>
              <span className="h-px flex-1 bg-bordure" />
              ou avec votre adresse e-mail
              <span className="h-px flex-1 bg-bordure" />
            </div>
          </div>
        )}

        <form onSubmit={envoyer} className={`${etape === "email" && externes.length > 0 ? "mt-4" : "mt-6"} flex flex-col gap-4`}>
          {etape === "email" && (
            <label className="flex flex-col gap-1.5 text-sm font-medium">
              Adresse e-mail professionnelle
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                autoComplete="email"
                placeholder="vous@entreprise.fr"
                className={champ}
              />
            </label>
          )}
          {etape === "inscription" && (
            <label className="flex flex-col gap-1.5 text-sm font-medium">
              Nom de l'entreprise
              <input
                value={entreprise}
                onChange={(e) => setEntreprise(e.target.value)}
                autoComplete="organization"
                placeholder="Boulangerie Martin"
                maxLength={200}
                className={champ}
              />
            </label>
          )}
          {etape !== "email" && (
            <label className="flex flex-col gap-1.5 text-sm font-medium">
              Mot de passe
              <input
                type="password"
                required
                minLength={etape === "inscription" ? 10 : 1}
                value={motDePasse}
                onChange={(e) => setMotDePasse(e.target.value)}
                autoComplete={etape === "inscription" ? "new-password" : "current-password"}
                aria-describedby={etape === "inscription" ? "aide-mdp" : undefined}
                className={champ}
              />
              {etape === "inscription" && (
                <span id="aide-mdp" className="text-xs font-normal text-doux">
                  10 caractères minimum. Une phrase facile à retenir fait un bon mot de passe.
                </span>
              )}
            </label>
          )}

          {erreur && (
            <p role="alert" className="rounded-xl bg-erreur/10 px-4 py-3 text-sm text-erreur">
              {erreur}
            </p>
          )}

          <button type="submit" disabled={envoi} className={`${boutonPrincipal} w-full justify-center py-3 disabled:opacity-60`}>
            {envoi ? "Un instant…" : etape === "email" ? "Continuer" : etape === "connexion" ? "Se connecter" : "Créer mon espace"}
          </button>
          {etape !== "email" && (
            <button
              type="button"
              onClick={() => {
                setEtape("email");
                setMotDePasse("");
                setErreur(null);
              }}
              className="text-sm text-doux hover:text-texte"
            >
              Utiliser une autre adresse
            </button>
          )}
        </form>

        <p className="mt-6 text-xs leading-relaxed text-doux">
          En continuant, vous acceptez que vos données soient traitées pour fournir le service. Simplmarket ne
          les revend jamais.{" "}
          <a href="#rgpd" onClick={onFermer} className="text-accent hover:underline">
            Vos données et le RGPD
          </a>
        </p>
      </div>
    </div>
  );
}
