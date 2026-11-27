/** Catalogue des connecteurs : les outils et comptes avec lesquels les experts travaillent.
 *
 * Un seul endroit décrit chaque connecteur (groupe, description, experts qui s'en servent) et calcule son
 * état à partir des comptes Google et des réseaux : la page Connecteurs et la fiche de chaque expert le lisent.
 */
import { useQuery } from "@tanstack/react-query";
import { api, type ChoixAgent, type CompteReseau, type EtatBrevo, type EtatGoogle } from "./api";

export type Groupe = "reseaux" | "email" | "site" | "google" | "pub";

export const GROUPES: { cle: Groupe | "tous"; libelle: string }[] = [
  { cle: "tous", libelle: "Tous" },
  { cle: "reseaux", libelle: "Réseaux sociaux" },
  { cle: "email", libelle: "E-mailing" },
  { cle: "site", libelle: "Site et fiches" },
  { cle: "google", libelle: "Google" },
  { cle: "pub", libelle: "Publicité" },
];

export type CleConnecteur =
  | "meta"
  | "linkedin"
  | "tiktok"
  | "page_facebook"
  | "wordpress"
  | "shopify"
  | "wix"
  | "google_business"
  | "search_console"
  | "pagespeed"
  | "google_ads"
  | "meta_ads"
  | "linkedin_ads"
  | "brevo";

export interface Connecteur {
  cle: CleConnecteur;
  nom: string;
  groupe: Groupe;
  description: string;
  // Initiales et couleur de la pastille (pas de logo de marque).
  sigle: string;
  couleur: string;
  agents: Exclude<ChoixAgent, "auto">[];
  // Adresse qui lance la connexion ; absente pour un connecteur pas encore disponible.
  connexion?: string;
  bientot?: boolean;
}

export const CATALOGUE: Connecteur[] = [
  {
    cle: "meta",
    nom: "Facebook et Instagram",
    groupe: "reseaux",
    description: "Publie vos posts, répond aux commentaires et aux messages de votre Page et de votre Instagram professionnel.",
    sigle: "f",
    couleur: "#1877f2",
    agents: ["social", "reporting"],
    connexion: "/api/reseaux/meta/connexion",
  },
  {
    cle: "linkedin",
    nom: "LinkedIn",
    groupe: "reseaux",
    description: "Publie sur la page de votre entreprise et répond aux commentaires.",
    sigle: "in",
    couleur: "#0a66c2",
    agents: ["social", "reporting"],
    connexion: "/api/reseaux/linkedin/connexion",
  },
  {
    cle: "tiktok",
    nom: "TikTok",
    groupe: "reseaux",
    description: "Envoie vos vidéos et photos en brouillon dans votre appli TikTok, et suit vos abonnés.",
    sigle: "Tk",
    couleur: "#111111",
    agents: ["social"],
    connexion: "/api/reseaux/tiktok/connexion",
  },
  {
    cle: "brevo",
    nom: "Brevo",
    groupe: "email",
    description: "Envoie vos campagnes e-mail à vos contacts, avec lien de désinscription et statistiques.",
    sigle: "B",
    couleur: "#0b996e",
    agents: ["contenu", "ads"],
  },
  {
    cle: "page_facebook",
    nom: "Page Facebook",
    groupe: "site",
    description: "Modifie la Page elle-même : description, photo de couverture, horaires et coordonnées.",
    sigle: "P",
    couleur: "#1877f2",
    agents: ["social"],
    connexion: "/api/reseaux/meta/connexion",
  },
  {
    cle: "wordpress",
    nom: "WordPress",
    groupe: "site",
    description: "Publie vos articles, corrige les textes de vos pages et vos balises SEO.",
    sigle: "W",
    couleur: "#21759b",
    agents: ["contenu", "seo"],
    bientot: true,
  },
  {
    cle: "shopify",
    nom: "Shopify",
    groupe: "site",
    description: "Publie les articles du blog de votre boutique et améliore vos fiches produits.",
    sigle: "S",
    couleur: "#5e8e3e",
    agents: ["contenu", "seo"],
    bientot: true,
  },
  {
    cle: "wix",
    nom: "Wix",
    groupe: "site",
    description: "Publie vos articles de blog et met à jour le référencement de vos pages.",
    sigle: "Wx",
    couleur: "#111111",
    agents: ["contenu", "seo"],
    bientot: true,
  },
  {
    cle: "google_business",
    nom: "Fiche Google Business",
    groupe: "google",
    description: "Met à jour vos horaires sur Google Maps, publie des actualités et répond aux avis.",
    sigle: "G",
    couleur: "#34a853",
    agents: ["seo", "social"],
    bientot: true,
  },
  {
    cle: "search_console",
    nom: "Google Search Console",
    groupe: "google",
    description: "Donne à l'expert SEO vos vraies recherches Google, vos clics et vos positions.",
    sigle: "G",
    couleur: "#4285f4",
    agents: ["seo", "reporting"],
    connexion: "/api/google/connexion",
  },
  {
    cle: "pagespeed",
    nom: "PageSpeed Insights",
    groupe: "google",
    description: "Mesure la vitesse de votre site. Fonctionne sans connexion.",
    sigle: "PS",
    couleur: "#f4b400",
    agents: ["seo"],
  },
  {
    cle: "google_ads",
    nom: "Google Ads",
    groupe: "pub",
    description: "Crée vos campagnes Google, toujours en pause : vous les activez après vérification.",
    sigle: "Ad",
    couleur: "#fbbc04",
    agents: ["ads", "reporting"],
    connexion: "/api/google/connexion",
  },
  {
    cle: "meta_ads",
    nom: "Meta Ads",
    groupe: "pub",
    description: "Prépare vos publicités Facebook et Instagram, en pause.",
    sigle: "M",
    couleur: "#0866ff",
    agents: ["ads", "reporting"],
    connexion: "/api/reseaux/meta/connexion",
  },
  {
    cle: "linkedin_ads",
    nom: "LinkedIn Ads",
    groupe: "pub",
    description: "Prépare vos campagnes LinkedIn, en brouillon.",
    sigle: "in",
    couleur: "#0a66c2",
    agents: ["ads"],
    connexion: "/api/reseaux/linkedin/connexion",
  },
];

/** connecte : prêt à servir ; a_choisir : compte connecté mais page ou compte publicitaire à choisir. */
export type Etat = "connecte" | "a_choisir" | "disponible" | "indisponible" | "bientot";

export interface EtatConnecteur {
  etat: Etat;
  detail: string;
}

export function etatDe(
  c: Connecteur,
  google?: EtatGoogle,
  reseaux?: CompteReseau[],
  brevo?: EtatBrevo,
): EtatConnecteur {
  if (c.bientot) return { etat: "bientot", detail: "Bientôt disponible" };
  const reseau = (p: string) => reseaux?.find((r) => r.plateforme === p);
  const compte = (r: CompteReseau | undefined, choix: string | null | undefined, quoi: string): EtatConnecteur =>
    !r?.configure
      ? { etat: "indisponible", detail: "Bientôt disponible" }
      : !r.connecte
        ? { etat: "disponible", detail: "" }
        : choix
          ? { etat: "connecte", detail: choix }
          : { etat: "a_choisir", detail: `${quoi} à choisir` };
  const meta = reseau("meta");
  const linkedin = reseau("linkedin");
  switch (c.cle) {
    case "meta":
      return compte(meta, meta?.choix.page, "Page");
    case "page_facebook":
      return compte(meta, meta?.choix.page, "Page");
    case "meta_ads":
      return compte(meta, meta?.choix.compte_pub, "Compte publicitaire");
    case "linkedin":
      return compte(linkedin, linkedin?.choix.organisation, "Page entreprise");
    case "linkedin_ads":
      return compte(linkedin, linkedin?.choix.compte_pub, "Compte publicitaire");
    case "tiktok": {
      const t = reseau("tiktok");
      return compte(t, t?.compte || (t?.connecte ? "connecté" : null), "Compte");
    }
    case "brevo":
      if (!brevo?.connecte) return { etat: "disponible", detail: "" };
      return brevo.expediteur && brevo.liste
        ? { etat: "connecte", detail: brevo.liste }
        : { etat: "a_choisir", detail: "Expéditeur et liste à choisir" };
    case "pagespeed":
      return { etat: "connecte", detail: "sans connexion" };
    case "search_console":
      if (!google?.configure) return { etat: "indisponible", detail: "Bientôt disponible" };
      if (!google.connecte) return { etat: "disponible", detail: "" };
      return google.site_search_console
        ? { etat: "connecte", detail: google.site_search_console }
        : { etat: "a_choisir", detail: "Site à choisir" };
    case "google_ads":
      if (!google?.configure || !google.ads_configure) return { etat: "indisponible", detail: "Bientôt disponible" };
      return google.connecte ? { etat: "connecte", detail: google.email } : { etat: "disponible", detail: "" };
    default:
      return { etat: "indisponible", detail: "" };
  }
}

export function useConnecteurs() {
  const google = useQuery({ queryKey: ["google"], queryFn: api.google });
  const reseaux = useQuery({ queryKey: ["reseaux"], queryFn: api.reseaux });
  const brevo = useQuery({ queryKey: ["brevo"], queryFn: api.brevo });
  const charge = google.isSuccess || reseaux.isSuccess;
  return {
    charge,
    liste: CATALOGUE.map((c) => ({ ...c, ...etatDe(c, google.data, reseaux.data, brevo.data) })),
  };
}

/** Ouvre la page Connecteurs depuis n'importe où (fiche d'un expert, conversation). */
export function allerAuxConnecteurs() {
  window.dispatchEvent(new CustomEvent("simplmarket:connecteurs"));
}
