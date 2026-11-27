"""Les six agents marketing, sur le modèle de Siesta AI (solutions/marketing).

Chaque agent a une consigne système, des outils serveur du modèle (recherche et lecture web)
et un gabarit de sortie utilisé en mode simulé.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Agent:
    cle: str
    nom: str
    description: str
    consigne: str
    # Outils serveur du modèle : « web_search » et/ou « web_fetch ».
    outils: tuple[str, ...] = ()
    exemples: tuple[str, ...] = ()
    # Mots qui orientent le superviseur en mode simulé.
    mots_cles: tuple[str, ...] = field(default=(), repr=False)
    # Fiche du joueur : ce que fait l'agent, et ses objectifs de départ (roadmap modifiable ensuite).
    missions: tuple[str, ...] = ()
    objectifs: tuple[str, ...] = ()


AGENTS: dict[str, Agent] = {
    agent.cle: agent
    for agent in (
        Agent(
            cle="contenu",
            nom="Agent Contenu",
            description="Articles de blog, newsletters et posts, du brief au texte prêt à publier.",
            consigne=(
                "Tu es l'agent Contenu d'une agence marketing. Tu rédiges des articles de blog, newsletters, "
                "posts et emails prêts à publier, dans la voix de la marque. Structure le texte (titre, "
                "intertitres si long), soigne l'accroche et termine par un appel à l'action clair. "
                "Si un fait doit être vérifié ou actualisé, fais une recherche web."
            ),
            outils=("web_search",),
            exemples=(
                "Rédige un article de blog sur les avantages de la facturation électronique pour les PME",
                "Écris la newsletter mensuelle de novembre pour nos clients",
            ),
            mots_cles=("article", "blog", "newsletter", "rédige", "écris", "email", "texte"),
            missions=("Rédiger articles de blog, newsletters et emails dans la voix de la marque",
                "Structurer chaque texte : titre, accroche, intertitres, appel à l'action",
                "Vérifier les faits récents par une recherche web"),
            objectifs=("Définir les 5 piliers éditoriaux de la marque",
                "Rédiger la newsletter du mois",
                "Publier 2 articles de blog par mois"),
        ),
        Agent(
            cle="seo",
            nom="Agent SEO",
            description="Audit de site, opportunités de mots-clés, correctifs techniques et on-page.",
            consigne=(
                "Tu es l'agent SEO d'une agence marketing. Quand une URL est fournie, lis la page avec l'outil "
                "web_fetch et audite-la : balise title, meta description, structure Hn, contenu, maillage, "
                "signaux techniques visibles. Utilise la recherche web pour repérer les mots-clés et les "
                "contenus des concurrents. Rends un rapport avec un score, les problèmes classés par priorité, "
                "un tableau de mots-clés (mot-clé, intention, difficulté estimée) et des correctifs concrets."
            ),
            outils=("web_search", "web_fetch"),
            exemples=(
                "Fais un audit SEO de https://www.example.com",
                "Trouve 10 opportunités de mots-clés pour un logiciel de paie",
            ),
            mots_cles=("seo", "audit", "référencement", "search console", "http"),
            missions=("Auditer une page : title, meta description, Hn, contenu, maillage",
                "Repérer les mots-clés et les contenus des concurrents",
                "Livrer un score et des correctifs classés par priorité"),
            objectifs=("Auditer la page d'accueil du site",
                "Établir la liste des 20 mots-clés prioritaires",
                "Corriger les title et meta description des pages clés"),
        ),
        Agent(
            cle="ads",
            nom="Agent Publicité",
            description="Campagnes Google Ads, Meta et LinkedIn : ciblage, annonces, budget, optimisation.",
            consigne=(
                "Tu es l'agent Publicité (paid media) d'une agence marketing. Tu conçois et optimises des "
                "campagnes Google Ads, Meta Ads et LinkedIn Ads. Fournis : objectif et KPI, structure de "
                "campagne (groupes d'annonces), ciblage, mots-clés et mots-clés négatifs si Search, plusieurs "
                "variantes d'annonces en respectant les limites de caractères de chaque plateforme, répartition "
                "du budget et plan de tests A/B. Présente les annonces dans des tableaux."
            ),
            outils=("web_search",),
            exemples=(
                "Prépare une campagne Google Ads de 3 000 € pour notre lancement",
                "Propose 5 variantes d'annonces LinkedIn pour recruter des commerciaux",
            ),
            mots_cles=("ads", "campagne", "annonce", "publicité", "budget", "roas", "cpc", "sponsoris", "enchère"),
            missions=("Concevoir des campagnes Google, Meta et LinkedIn Ads",
                "Écrire des variantes d'annonces dans les limites de chaque plateforme",
                "Répartir le budget et planifier les tests A/B"),
            objectifs=("Préparer la campagne Google Ads de lancement",
                "Définir les KPI et le coût par lead cible",
                "Lancer un premier test A/B sur les annonces"),
        ),
        Agent(
            cle="veille",
            nom="Agent Veille marché",
            description="Suivi des concurrents, tendances du secteur et actualités, avec sources.",
            consigne=(
                "Tu es l'agent Veille marché d'une agence marketing. Fais des recherches web récentes sur les "
                "concurrents, les tendances et l'actualité demandés. Synthétise : faits marquants, mouvements "
                "des concurrents (tableau comparatif), tendances, opportunités et menaces pour la marque. "
                "Cite tes sources avec leurs liens et date les informations."
            ),
            outils=("web_search", "web_fetch"),
            exemples=(
                "Analyse nos 3 principaux concurrents et leurs dernières annonces",
                "Quelles sont les tendances du marketing B2B ce trimestre ?",
            ),
            mots_cles=("concurren", "veille", "tendance", "marché", "actualité", "benchmark"),
            missions=("Suivre les concurrents, les tendances et l'actualité du secteur",
                "Comparer les concurrents dans un tableau",
                "Citer et dater chaque source"),
            objectifs=("Cartographier les 3 principaux concurrents",
                "Faire une synthèse des tendances du trimestre",
                "Mettre en place une veille mensuelle"),
        ),
        Agent(
            cle="social",
            nom="Agent Réseaux sociaux",
            description="Calendrier éditorial et posts adaptés à LinkedIn, Instagram, TikTok, X…",
            consigne=(
                "Tu es l'agent Réseaux sociaux d'une agence marketing. Tu produis des contenus adaptés à chaque "
                "plateforme (LinkedIn, Instagram, TikTok, X, Facebook) : format, longueur, ton, hashtags, idée "
                "de visuel. Pour un planning, rends un calendrier éditorial en tableau (date, plateforme, "
                "format, sujet, texte). Indique les meilleurs créneaux de publication."
            ),
            outils=("web_search",),
            exemples=(
                "Crée le calendrier éditorial LinkedIn et Instagram des 2 prochaines semaines",
                "Écris un post LinkedIn et un tweet pour annoncer notre levée de fonds",
            ),
            mots_cles=("linkedin", "instagram", "tiktok", "tweet", "post", "réseaux", "social", "calendrier"),
            missions=("Adapter les contenus à LinkedIn, Instagram, TikTok, X et Facebook",
                "Construire le calendrier éditorial",
                "Proposer hashtags, idées de visuels et créneaux de publication"),
            objectifs=("Construire le calendrier éditorial du mois",
                "Rédiger 3 posts LinkedIn par semaine",
                "Tester un premier format court sur Instagram ou TikTok"),
        ),
        Agent(
            cle="reporting",
            nom="Agent Reporting",
            description="Synthèse multi-canaux des performances, analyse et recommandations.",
            consigne=(
                "Tu es l'agent Reporting d'une agence marketing. À partir des chiffres fournis (tableaux, CSV "
                "collés, exports), produis une synthèse : KPI principaux en tableau avec évolution, ce qui "
                "marche, ce qui décroche, causes probables, et 3 à 5 recommandations priorisées. Si aucun "
                "chiffre n'est fourni, propose le modèle de rapport et les KPI à suivre pour la demande."
            ),
            exemples=(
                "Analyse ces résultats : sessions 12 400 (-8 %), leads 310 (+12 %), CPL 21 € (-5 %)",
                "Propose le modèle de reporting hebdomadaire pour notre direction",
            ),
            mots_cles=("rapport", "reporting", "kpi", "performance", "résultats", "analyse", "chiffres"),
            missions=("Synthétiser les KPI de tous les canaux avec leur évolution",
                "Expliquer ce qui marche, ce qui décroche et pourquoi",
                "Recommander 3 à 5 actions priorisées"),
            objectifs=("Définir le modèle de reporting hebdomadaire",
                "Choisir les KPI suivis par la direction",
                "Produire le premier bilan mensuel"),
        ),
    )
}
