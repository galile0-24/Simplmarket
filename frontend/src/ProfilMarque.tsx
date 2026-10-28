import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api, type Marque } from "./api";
import { boutonPrincipal } from "./ui";

const CHAMPS: { cle: keyof Marque; libelle: string; aide: string; long?: boolean }[] = [
  { cle: "nom", libelle: "Nom de la marque", aide: "Facturo" },
  { cle: "site", libelle: "Site web", aide: "https://www.facturo.fr" },
  { cle: "secteur", libelle: "Secteur", aide: "Logiciel SaaS de facturation" },
  { cle: "description", libelle: "Description de l'offre", aide: "Ce que vous vendez, à qui, et pourquoi c'est mieux", long: true },
  { cle: "cible", libelle: "Cible", aide: "Dirigeants de PME de 5 à 50 salariés" },
  { cle: "ton", libelle: "Ton de la marque", aide: "Direct, chaleureux, sans jargon, tutoiement" },
  { cle: "concurrents", libelle: "Concurrents", aide: "Concurrent A, Concurrent B" },
];

const VIDE: Marque = { nom: "", site: "", secteur: "", description: "", cible: "", ton: "", concurrents: "" };
const champ =
  "w-full rounded-md border border-bordure bg-fond px-3 py-2 text-sm outline-none transition-colors placeholder:text-doux/70 focus:border-bordure-forte focus:ring-2 focus:ring-bordure";

export default function ProfilMarque() {
  const marque = useQuery({ queryKey: ["marque"], queryFn: api.marque });
  const [valeurs, setValeurs] = useState<Marque>(VIDE);
  useEffect(() => {
    if (marque.data) setValeurs(marque.data);
  }, [marque.data]);
  const enregistrer = useMutation({ mutationFn: () => api.enregistrerMarque(valeurs) });

  return (
    <div className="flex-1 overflow-y-auto bg-fond-doux">
      <div className="mx-auto max-w-3xl px-4 py-10">
        <h1 className="text-3xl font-semibold tracking-tighter">Profil de marque</h1>
        <p className="mt-2 text-doux">Le contexte partagé par les six agents.</p>

        <form
          className="mt-8 overflow-hidden rounded-lg border border-bordure bg-fond"
          onSubmit={(e) => {
            e.preventDefault();
            enregistrer.mutate();
          }}
        >
          <div className="space-y-5 p-6">
            <div>
              <h2 className="text-lg font-semibold tracking-tight">Identité</h2>
              <p className="mt-1 text-sm text-doux">
                Chaque livrable est écrit pour cette marque, dans son ton, face à ses concurrents.
              </p>
            </div>
            <div className="grid gap-5 sm:grid-cols-2">
              {CHAMPS.map((c) => (
                <label key={c.cle} className={`block space-y-1.5 ${c.long ? "sm:col-span-2" : ""}`}>
                  <span className="text-[13px] text-doux">{c.libelle}</span>
                  {c.long ? (
                    <textarea
                      rows={4}
                      value={valeurs[c.cle]}
                      placeholder={c.aide}
                      onChange={(e) => setValeurs({ ...valeurs, [c.cle]: e.target.value })}
                      className={champ}
                    />
                  ) : (
                    <input
                      value={valeurs[c.cle]}
                      placeholder={c.aide}
                      onChange={(e) => setValeurs({ ...valeurs, [c.cle]: e.target.value })}
                      className={champ}
                    />
                  )}
                </label>
              ))}
            </div>
          </div>
          <div className="flex items-center gap-3 border-t border-bordure bg-fond-doux px-6 py-3">
            <p className="text-sm text-doux">
              {enregistrer.isSuccess
                ? "Profil enregistré."
                : enregistrer.error
                  ? enregistrer.error.message
                  : "S'applique aux prochaines demandes."}
            </p>
            <button type="submit" disabled={enregistrer.isPending} className={`${boutonPrincipal} ml-auto`}>
              Enregistrer
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
