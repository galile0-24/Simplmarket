/** Le bouton + des zones de saisie : joindre des images à une demande, comme dans un assistant. */
import { useRef, useState } from "react";
import { api, urlMedia, type MediaClient } from "./api";

export const MAX_IMAGES = 4;

interface Jointe {
  cle: string;
  nom: string;
  apercu: string;
  media?: MediaClient;
}

export function useImagesJointes() {
  const [jointes, setJointes] = useState<Jointe[]>([]);
  const [erreur, setErreur] = useState("");

  const ajouter = (fichiers: File[]) => {
    const place = MAX_IMAGES - jointes.length;
    setErreur(fichiers.length > place ? `${MAX_IMAGES} images au maximum par demande.` : "");
    for (const fichier of fichiers.slice(0, Math.max(place, 0))) {
      const cle = crypto.randomUUID();
      const apercu = URL.createObjectURL(fichier);
      setJointes((liste) => [...liste, { cle, nom: fichier.name, apercu }]);
      api.envoyerMedia(fichier).then(
        (media) => setJointes((liste) => liste.map((j) => (j.cle === cle ? { ...j, media } : j))),
        (e: Error) => {
          URL.revokeObjectURL(apercu);
          setJointes((liste) => liste.filter((j) => j.cle !== cle));
          setErreur(`${fichier.name} : ${e.message}`);
        },
      );
    }
  };

  const retirer = (j: Jointe) => {
    URL.revokeObjectURL(j.apercu);
    setJointes((liste) => liste.filter((x) => x.cle !== j.cle));
    if (j.media) api.retirerMedia(j.media.id).catch(() => undefined);
  };

  const vider = () => {
    jointes.forEach((j) => URL.revokeObjectURL(j.apercu));
    setJointes([]);
    setErreur("");
  };

  return {
    jointes,
    erreur,
    ajouter,
    retirer,
    vider,
    enCours: jointes.some((j) => !j.media),
    ids: jointes.flatMap((j) => (j.media ? [j.media.id] : [])),
  };
}

export type ImagesJointes = ReturnType<typeof useImagesJointes>;

export function BoutonPlus({ images, className = "h-9 w-9" }: { images: ImagesJointes; className?: string }) {
  const champ = useRef<HTMLInputElement>(null);
  const plein = images.jointes.length >= MAX_IMAGES;
  return (
    <>
      <input
        ref={champ}
        type="file"
        multiple
        accept="image/jpeg,image/png,image/webp"
        className="hidden"
        onChange={(e) => {
          images.ajouter(Array.from(e.target.files ?? []));
          e.target.value = "";
        }}
      />
      <button
        type="button"
        onClick={() => champ.current?.click()}
        disabled={plein}
        aria-label="Ajouter des images"
        title={plein ? `${MAX_IMAGES} images au maximum` : "Ajouter des images (JPEG, PNG ou WebP, 10 Mo)"}
        className={`flex shrink-0 items-center justify-center rounded-full text-doux transition-colors hover:bg-fond-survol hover:text-texte focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none disabled:opacity-30 ${className}`}
      >
        <svg aria-hidden viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
          <path d="M12 5v14M5 12h14" />
        </svg>
      </button>
    </>
  );
}

export function Vignettes({ images }: { images: ImagesJointes }) {
  if (!images.jointes.length && !images.erreur) return null;
  return (
    <div className="space-y-1.5">
      {!!images.jointes.length && (
        <ul className="flex flex-wrap gap-2">
          {images.jointes.map((j) => (
            <li key={j.cle} className="relative h-16 w-16">
              <img
                src={j.apercu}
                alt={j.nom}
                className={`h-16 w-16 rounded-xl border border-bordure object-cover ${j.media ? "" : "animate-pulse opacity-50"}`}
              />
              <button
                type="button"
                onClick={() => images.retirer(j)}
                aria-label={`Retirer ${j.nom}`}
                className="absolute -top-1.5 -right-1.5 flex h-5 w-5 items-center justify-center rounded-full bg-texte text-xs leading-none text-fond"
              >
                ×
              </button>
            </li>
          ))}
        </ul>
      )}
      {images.erreur && <p role="alert" className="text-[13px] text-erreur">{images.erreur}</p>}
    </div>
  );
}

/** Les images jointes à une mission déjà envoyée. */
export function ImagesMission({ medias }: { medias: MediaClient[] }) {
  if (!medias.length) return null;
  return (
    <div className="flex flex-wrap justify-end gap-2">
      {medias.map((m) => (
        <a key={m.id} href={urlMedia(m.id)} target="_blank" rel="noreferrer">
          <img src={urlMedia(m.id)} alt={m.nom} loading="lazy" className="h-28 w-28 rounded-xl border border-bordure object-cover" />
        </a>
      ))}
    </div>
  );
}
