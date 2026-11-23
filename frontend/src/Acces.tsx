import { useEffect, useRef, useState } from "react";
import { api, type Moi } from "./api";
import { Logo, boutonPrincipal } from "./ui";

const champ =
  "w-full rounded-xl border border-bordure bg-fond px-4 py-3 text-[15px] outline-none transition-colors placeholder:text-doux/70 focus:border-accent focus:ring-2 focus:ring-accent/15";

type Etape = "email" | "connexion" | "inscription";

/**
 * Fenêtre d'accès ouverte par-dessus la vitrine : l'adresse e-mail d'abord, puis le mot de passe
 * (compte existant) ou la création de l'espace (nouvelle adresse).
 */
export default function FenetreAcces({
  intention,
  onFermer,
  onConnecte,
}: {
  // « inscription » : ouverte par « Commencer » ; « connexion » : par « Se connecter ».
  intention: "connexion" | "inscription";
  onFermer: () => void;
  onConnecte: (moi: Moi) => void;
}) {
  const [etape, setEtape] = useState<Etape>("email");
  const [email, setEmail] = useState("");
  const [motDePasse, setMotDePasse] = useState("");
  const [entreprise, setEntreprise] = useState("");
  const [erreur, setErreur] = useState<string | null>(null);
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

        <form onSubmit={envoyer} className="mt-6 flex flex-col gap-4">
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
