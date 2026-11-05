import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import Composition from "./Composition";
import Connexions from "./Connexions";
import ProfilMarque from "./ProfilMarque";
import Supervision from "./Supervision";
import { FournisseurJoueurs, Logo } from "./ui";

type Onglet = "composition" | "marque" | "connexions" | "supervision";

const ONGLETS: { cle: Onglet; libelle: string }[] = [
  { cle: "composition", libelle: "Composition" },
  { cle: "marque", libelle: "Profil de marque" },
  { cle: "connexions", libelle: "Connexions" },
  { cle: "supervision", libelle: "Supervision" },
];

export default function App() {
  // Retour de la connexion Google (?google=ok|refus|erreur) : on ouvre l'onglet Connexions et on nettoie l'URL.
  const [retourGoogle] = useState(() => {
    const valeur = new URLSearchParams(window.location.search).get("google");
    if (valeur) window.history.replaceState(null, "", window.location.pathname);
    return valeur;
  });
  const [onglet, setOnglet] = useState<Onglet>(retourGoogle ? "connexions" : "composition");
  const info = useQuery({ queryKey: ["info"], queryFn: api.info });

  return (
    <FournisseurJoueurs>
      <div className="flex h-dvh flex-col">
        <header className="border-b border-bordure bg-fond">
          <div className="flex h-14 items-center gap-3 px-4 sm:px-6">
            <Logo />
            <span className="text-bordure-forte">/</span>
            <span className="text-sm font-medium">Simplmarket</span>
            {info.data && (
              <span className="rounded-full border border-bordure px-2 py-0.5 text-xs text-doux">
                {info.data.generateur === "simule" ? "Simulé" : info.data.modele}
              </span>
            )}
            {info.data && (
              <span className="ml-auto hidden font-mono text-xs text-doux sm:inline">api · {info.data.pod}</span>
            )}
          </div>
          <nav className="-mb-px flex gap-1 overflow-x-auto px-2 sm:px-4">
            {ONGLETS.map((o) => (
              <button
                key={o.cle}
                onClick={() => setOnglet(o.cle)}
                className={`relative px-3 pt-1 pb-3 text-sm whitespace-nowrap transition-colors ${
                  onglet === o.cle ? "text-texte" : "text-doux hover:text-texte"
                }`}
              >
                {o.libelle}
                {onglet === o.cle && <span className="absolute inset-x-2 bottom-0 h-0.5 rounded-full bg-texte" />}
              </button>
            ))}
          </nav>
        </header>

        <div className="flex min-h-0 flex-1">
          {onglet === "composition" && <Composition />}
          {onglet === "marque" && <ProfilMarque />}
          {onglet === "connexions" && <Connexions retourGoogle={retourGoogle} />}
          {onglet === "supervision" && <Supervision />}
        </div>
      </div>
    </FournisseurJoueurs>
  );
}
