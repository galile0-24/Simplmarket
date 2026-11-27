import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type CleAgent, type Objectif, type StatutObjectif } from "./api";
import { boutonSecondaire } from "./ui";

const COLONNES: { statut: StatutObjectif; libelle: string; point: string }[] = [
  { statut: "a_faire", libelle: "À faire", point: "bg-bordure-forte" },
  { statut: "en_cours", libelle: "En cours", point: "bg-attente" },
  { statut: "fait", libelle: "Fait", point: "bg-succes" },
];

const SUIVANT: Record<StatutObjectif, StatutObjectif> = { a_faire: "en_cours", en_cours: "fait", fait: "a_faire" };

/** Ce que le joueur doit faire : objectifs à faire, en cours et faits, modifiables. */
export default function Roadmap({ agent }: { agent: CleAgent }) {
  const client = useQueryClient();
  const [titre, setTitre] = useState("");
  const objectifs = useQuery({ queryKey: ["objectifs", agent], queryFn: () => api.objectifs(agent) });
  const rafraichir = () => client.invalidateQueries({ queryKey: ["objectifs", agent] });
  const ajouter = useMutation({
    mutationFn: (t: string) => api.ajouterObjectif(agent, t),
    onSuccess: () => {
      setTitre("");
      rafraichir();
    },
  });
  const modifier = useMutation({
    mutationFn: ({ id, ...modif }: { id: string; titre?: string; statut?: StatutObjectif }) =>
      api.modifierObjectif(id, modif),
    onSuccess: rafraichir,
  });
  const supprimer = useMutation({ mutationFn: api.supprimerObjectif, onSuccess: rafraichir });
  const erreur = objectifs.error ?? ajouter.error ?? modifier.error ?? supprimer.error;
  const valide = titre.trim().length >= 2 && !ajouter.isPending;

  return (
    <section>
      <h2 className="text-sm font-medium">Roadmap</h2>
      <p className="mt-1 text-[13px] text-doux">Cliquez sur la pastille d'un objectif pour le faire avancer.</p>

      <div className="mt-4 space-y-5">
        {COLONNES.map((col) => {
          const liste = objectifs.data?.filter((o) => o.statut === col.statut) ?? [];
          return (
            <div key={col.statut}>
              <p className="mb-1.5 flex items-center gap-2 text-xs text-doux">
                <span className={`h-2 w-2 rounded-full ${col.point}`} />
                {col.libelle} · {liste.length}
              </p>
              <ul className="divide-y divide-bordure overflow-hidden rounded-md border border-bordure">
                {liste.map((o) => (
                  <LigneObjectif
                    key={o.id}
                    objectif={o}
                    onAvancer={() => modifier.mutate({ id: o.id, statut: SUIVANT[o.statut] })}
                    onRenommer={(t) => modifier.mutate({ id: o.id, titre: t })}
                    onSupprimer={() => supprimer.mutate(o.id)}
                  />
                ))}
                {liste.length === 0 && <li className="px-3 py-2 text-[13px] text-doux">Rien ici.</li>}
              </ul>
            </div>
          );
        })}
      </div>

      <form
        className="mt-5 flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (valide) ajouter.mutate(titre.trim());
        }}
      >
        <input
          value={titre}
          onChange={(e) => setTitre(e.target.value)}
          placeholder="Nouvel objectif…"
          className="h-9 min-w-0 flex-1 rounded-md border border-bordure bg-fond px-3 text-sm outline-none focus:border-bordure-forte"
        />
        <button type="submit" disabled={!valide} className={boutonSecondaire}>
          Ajouter
        </button>
      </form>
      {erreur && <p className="mt-2 text-sm text-erreur">{erreur.message}</p>}
    </section>
  );
}

function LigneObjectif({
  objectif,
  onAvancer,
  onRenommer,
  onSupprimer,
}: {
  objectif: Objectif;
  onAvancer: () => void;
  onRenommer: (titre: string) => void;
  onSupprimer: () => void;
}) {
  const [edition, setEdition] = useState<string | null>(null);
  const col = COLONNES.find((c) => c.statut === objectif.statut)!;
  const valider = () => {
    const t = edition?.trim();
    if (t && t.length >= 2 && t !== objectif.titre) onRenommer(t);
    setEdition(null);
  };

  return (
    <li className="group flex items-center gap-3 px-3 py-2 text-sm">
      <button
        onClick={onAvancer}
        title={`Passer à « ${COLONNES.find((c) => c.statut === SUIVANT[objectif.statut])!.libelle} »`}
        className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-bordure hover:border-bordure-forte"
      >
        <span className={`h-2 w-2 rounded-full ${col.point}`} />
      </button>
      {edition === null ? (
        <span
          onDoubleClick={() => setEdition(objectif.titre)}
          title="Double-cliquez pour modifier"
          className={`min-w-0 flex-1 ${objectif.statut === "fait" ? "text-doux line-through" : ""}`}
        >
          {objectif.titre}
        </span>
      ) : (
        <input
          autoFocus
          value={edition}
          onChange={(e) => setEdition(e.target.value)}
          onBlur={valider}
          onKeyDown={(e) => {
            if (e.key === "Enter") valider();
            if (e.key === "Escape") setEdition(null);
          }}
          className="min-w-0 flex-1 rounded border border-bordure-forte bg-fond px-1.5 py-0.5 outline-none"
        />
      )}
      <button
        onClick={onSupprimer}
        title="Supprimer l'objectif"
        className="h-5 w-5 shrink-0 rounded text-doux hover:bg-fond-survol hover:text-texte sm:hidden sm:group-hover:block"
      >
        ×
      </button>
    </li>
  );
}
