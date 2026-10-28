import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api, type Marque } from "./api";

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

export default function ProfilMarque() {
  const marque = useQuery({ queryKey: ["marque"], queryFn: api.marque });
  const [valeurs, setValeurs] = useState<Marque>(VIDE);
  useEffect(() => {
    if (marque.data) setValeurs(marque.data);
  }, [marque.data]);
  const enregistrer = useMutation({ mutationFn: () => api.enregistrerMarque(valeurs) });

  return (
    <div className="flex-1 overflow-y-auto">
      <form
        className="mx-auto max-w-2xl space-y-5 px-4 py-10"
        onSubmit={(e) => {
          e.preventDefault();
          enregistrer.mutate();
        }}
      >
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Profil de marque</h1>
          <p className="mt-1 text-sm text-gris">
            Le contexte partagé par les six agents : chaque livrable est écrit pour cette marque, dans son ton.
          </p>
        </div>
        {CHAMPS.map((c) => (
          <label key={c.cle} className="block space-y-1.5">
            <span className="text-sm font-medium">{c.libelle}</span>
            {c.long ? (
              <textarea
                rows={4}
                value={valeurs[c.cle]}
                placeholder={c.aide}
                onChange={(e) => setValeurs({ ...valeurs, [c.cle]: e.target.value })}
                className="w-full rounded-lg border border-bordure bg-white p-2.5 text-sm outline-none focus:border-accent"
              />
            ) : (
              <input
                value={valeurs[c.cle]}
                placeholder={c.aide}
                onChange={(e) => setValeurs({ ...valeurs, [c.cle]: e.target.value })}
                className="w-full rounded-lg border border-bordure bg-white p-2.5 text-sm outline-none focus:border-accent"
              />
            )}
          </label>
        ))}
        <div className="flex items-center gap-3">
          <button
            type="submit"
            disabled={enregistrer.isPending}
            className="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent-fonce disabled:opacity-50"
          >
            Enregistrer
          </button>
          {enregistrer.isSuccess && <span className="text-sm text-emerald-700">Profil enregistré.</span>}
          {enregistrer.error && <span className="text-sm text-red-700">{enregistrer.error.message}</span>}
        </div>
      </form>
    </div>
  );
}
