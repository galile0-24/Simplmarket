# Simplmarket

**Simplmarket est une agence marketing en ligne, animée par une équipe d'agents IA**, pour les entreprises
qui n'ont pas de service marketing. Le client décrit son besoin en une phrase (« rédige la newsletter de
novembre », « audite notre site », « prépare une campagne Google Ads »…) et l'équipe lui renvoie un livrable
prêt à l'emploi, qu'il relit et approuve avant toute diffusion.

Depuis un seul espace, le client peut :

- **confier ses missions** à six experts : contenu, SEO, publicité, veille, réseaux sociaux et résultats, en
  joignant ses images si besoin ;
- **publier ou programmer** ses posts sur Facebook, Instagram, LinkedIn et TikTok, et retrouver tout son
  historique de publications ;
- **préparer ses campagnes** Google, Meta et LinkedIn Ads, créées en pause ou en brouillon ;
- **centraliser ses messages** et commentaires, avec des réponses proposées par l'IA ;
- **suivre ses résultats** et sa consommation dans un tableau de bord.

L'interface s'adapte à chaque entreprise : à partir de son site, Simplmarket reprend son logo, sa couleur et
son secteur. Chaque client dispose d'un espace isolé.

Ce dépôt contient l'**application** : code, images Docker, chart Helm et pipeline CI/CD.
L'infrastructure Azure (Terraform) et le rapport sont dans le dépôt
**[Simplmarket-infra](https://github.com/mehdi182003/Simplmarket-infra)**.

## Ce que fait l'application

Chaque demande suit le même chemin :

```
superviseur ──> un des 6 agents ──> relecture
                ├─ Contenu       articles, newsletters, posts
                ├─ SEO           audit d'une URL, mots-clés, correctifs
                ├─ Publicité     campagnes Google / Meta / LinkedIn Ads
                ├─ Veille marché concurrents, tendances, avec sources
                ├─ Réseaux       calendrier éditorial, posts par plateforme
                └─ Reporting     synthèse de KPI à partir de chiffres collés
```

- Le **superviseur** choisit l'agent adapté (on peut aussi l'imposer).
- L'**agent** produit le livrable ; l'agent SEO lit l'URL donnée, et les agents SEO et Veille cherchent aussi sur
  le web quand `RECHERCHE_WEB` est activé (impossible sur l'offre gratuite de Gemini).
- La **relecture** vérifie et améliore le livrable avant de le rendre.
- Le **profil de marque** (nom, cible, ton, concurrents) sert de contexte à tous les agents.
- On peut poursuivre une conversation (« ajoute une version Instagram ») et **approuver** un livrable :
  il est alors archivé dans Azure Blob Storage.

```
navigateur ──> Traefik (HTTPS) ──> frontend (nginx) ──/api──> api (FastAPI) ──> PostgreSQL (tâches, marque)
                                                                │      └──> Blob Storage (livrables approuvés)
                                                                └──> Redis (file ARQ) ──> worker ×N (LangGraph) ──> API Gemini
```

Par défaut, la génération est **simulée** : elle est gratuite, renvoie des livrables types et sert au développement et aux
tests de charge. Avec `GENERATEUR=gemini`, chaque agent appelle réellement le modèle.

## Lancer en local

Prérequis : Docker Desktop.

```bash
cp .env.example .env          # optionnel : par défaut la génération est simulée (gratuite)
docker compose up --build -d
```

- Interface : http://localhost:8080
- API : http://localhost:8000 (documentation interactive sur `/docs`)
- Logs des workers : `docker compose logs -f worker`

En local, rien n'est envoyé à Azure : l'archivage Blob et Application Insights ne s'activent que si leurs
variables sont renseignées.

### Sans Docker (développement de l'appli)

PostgreSQL et Redis doivent tourner en local (par exemple `docker compose up -d db redis`).

```bash
cd backend
python -m venv .venv && .venv/Scripts/pip install -r requirements-dev.txt
echo "DATABASE_URL=postgresql+asyncpg://agence:agence@localhost:5432/agence" > .env    # base locale de docker compose
.venv/Scripts/uvicorn app.api:app --reload --port 8000     # terminal 1
.venv/Scripts/arq app.worker.WorkerSettings                # terminal 2
cd ../frontend && npm install && npm run dev               # terminal 3 : http://localhost:5173
```

Tests : `cd backend && .venv/Scripts/pytest`. Ils ne font aucun appel réseau.

## Pipeline CI/CD (GitHub Actions)

GitHub Flow : `main` est protégée, chaque changement passe par une branche `feature/` et une pull request, et ne
peut être fusionné que si la CI est verte.

| Job | Quand | Ce qu'il vérifie ou fait |
|---|---|---|
| `backend` | chaque push et pull request | `pytest` (tests sans réseau) |
| `frontend` | idem | `npm ci` et `npm run build` |
| `chart` | idem | `helm lint` et rendu du chart |
| `secrets` | idem | Gitleaks sur tout l'historique |
| `images` | pull request | `docker build` des deux images |
| `deploy` | fusion dans `main`, ou « Run workflow » | construit les images, les pousse dans **ACR** avec le commit pour tag, puis met à jour AKS |

Le job `deploy` se connecte à Azure par **OIDC** (sans mot de passe stocké), avec une identité managée qui
n'accepte que la branche `main`. Il ne fait rien si l'environnement est éteint (`terraform destroy`).
Il est actif quand la variable du dépôt `DEPLOIEMENT_CONTINU` vaut `true`.

Configuration du dépôt (Settings > Secrets and variables > Actions) :
- **secrets :** `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` ;
- **variables :** `SUFFIXE` (celui de `prod.tfvars` dans le dépôt d'infrastructure) et `DEPLOIEMENT_CONTINU`.

## Déploiement sur Azure

1. **Infrastructure :** `terraform apply -var-file=prod.tfvars` dans le dépôt
   [Simplmarket-infra](https://github.com/mehdi182003/Simplmarket-infra). Cette commande crée le réseau, AKS, ACR,
   PostgreSQL, Blob, Key Vault, l'identité de l'application et la supervision.
2. **Application :** Actions > ci > **Run workflow** sur `main`. Le pipeline construit les images, les pousse dans
   ACR et installe le chart `k8s/` avec `deploiement/deployer.sh`.

`deploiement/deployer.sh` lit dans Azure les valeurs dont le chart a besoin : registre, identité, coffre, stockage
et Application Insights. Aucune n'est secrète. Il installe ensuite le chart par `az aks command invoke`. La
commande passe par Azure Resource Manager et s'exécute dans le cluster. L'API Kubernetes reste ainsi fermée à
Internet, sauf aux adresses des administrateurs.

Dans le cluster (espace `simplmarket`, Pod Security « restricted ») :

| Élément | Rôle |
|---|---|
| Traefik (dépendance du chart) | Point d'entrée HTTPS derrière l'Azure Load Balancer, certificat Let's Encrypt |
| `frontend` ×2 | nginx, sans root |
| `api` 2 à 4 (HPA sur le CPU) | FastAPI |
| `worker` 1 à 6 (KEDA, scaler PostgreSQL) | ARQ + LangGraph |
| `redis` | File ARQ, persistance AOF sur disque ZRS |
| `SecretProviderClass` | Secrets lus dans **Key Vault** par le pilote CSI, avec l'identité de l'application |
| `ServiceAccount` | **Workload Identity** : les pods agissent comme l'identité managée, sans secret |
| NetworkPolicies | Refus par défaut ; seuls Internet → Traefik → frontend → api → redis et worker → redis sont ouverts |

Changer un secret (par exemple la clé Gemini) : `terraform apply` dans le dépôt d'infrastructure met le coffre à
jour. Le pilote CSI recopie la nouvelle valeur en 2 minutes, puis
`kubectl -n simplmarket rollout restart deploy/api deploy/worker` la donne aux pods.

## Contrat de l'application

### Images

| Image | Dossier | Commande | Port |
|---|---|---|---|
| backend (API) | `backend/` | par défaut (`uvicorn app.api:app --host 0.0.0.0 --port 8000`) | 8000 |
| backend (worker) | même image | `arq app.worker.WorkerSettings` | aucun |
| frontend | `frontend/` | par défaut (nginx, sans root) | 8080 |

L'API et le worker partagent la même image : un seul build, deux Deployments.

### Variables d'environnement

| Variable | Utilisée par | Défaut | Rôle |
|---|---|---|---|
| `DATABASE_URL` | api, worker | **obligatoire** | **Secret** (Key Vault) : connexion PostgreSQL, pilote `asyncpg` |
| `REDIS_URL` | api, worker | `redis://localhost:6379/0` | File d'attente |
| `GENERATEUR` | worker | `simule` | `simule` (gratuit) ou `gemini` |
| `GEMINI_API_KEY` | worker | vide | **Secret** (Key Vault) |
| `MODELE_GEMINI` | worker | `gemini-3.5-flash-lite` | Modèle Gemini utilisé |
| `RECHERCHE_WEB` | worker | `true` | `false` sur l'offre gratuite de Gemini : pas de recherche Google, mais lecture des URL données |
| `EFFORT` | worker | `medium` | `low`, `medium` ou `high` |
| `DUREE_ETAPE_SIMULEE` | worker | `3` | Secondes pour l'étape de l'agent en mode simulé |
| `JOB_TIMEOUT` | worker | `600` | Au-delà, une tâche est considérée comme perdue et reprise ailleurs |
| `JOBS_PAR_WORKER` | worker | `5` | Tâches traitées en parallèle par un worker, et cible de KEDA |
| `STOCKAGE_URL` | api | vide | Compte Blob des livrables approuvés ; vide : pas d'archivage |
| `CONTENEUR_LIVRABLES` | api | `livrables` | Conteneur Blob |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | api, worker | vide | Télémétrie vers Application Insights ; vide : rien n'est envoyé |
| `OTEL_SERVICE_NAME` | api, worker | – | Nom du service dans Application Insights (`api` ou `worker`) |
| `API_URL` | frontend | `http://api:8000` | Adresse de l'API vue depuis nginx |

### Routes de l'API

| Route | Rôle |
|---|---|
| `POST /jobs` | `{demande, agent: "auto"\|"contenu"\|"seo"\|"ads"\|"veille"\|"social"\|"reporting", conversation_id?}` → 202 |
| `GET /jobs/{id}` · `POST /jobs/{id}/approuver` | État d'une tâche · validation humaine et archivage dans Blob |
| `POST /jobs/lot` | `{nombre}` : test de charge |
| `GET /conversations` · `GET /conversations/{id}` · `DELETE /conversations/{id}` | Fils de discussion |
| `GET /agents` | Catalogue des agents |
| `GET /marque` · `PUT /marque` | Profil de marque (le test de disponibilité d'Azure Monitor lit `/api/marque`) |
| `GET /health` · `GET /ready` | Sondes de Kubernetes : vie du processus · PostgreSQL et Redis joignables (sinon 503) |

nginx renvoie 404 sur `/api/health`, `/api/ready` et `/api/docs` : ces routes ne sortent pas du cluster.

### Télémétrie (Application Insights)

- Requêtes HTTP de l'API, appels sortants (Gemini, Blob) et journaux des loggers `app.*`. Les sondes ne sont pas envoyées.
- Métriques : `jobs_crees{agent}`, `jobs_en_file` (la mesure que suit KEDA), `jobs_finis{statut,agent}`,
  `jobs_repris`, `duree_etape{etape}`.

### Garanties de l'appli

- **Aucun état local** : tout est dans PostgreSQL, Redis et Blob. On peut lancer autant de copies de l'API
  et du worker qu'on veut, et en tuer n'importe laquelle.
- **Tables créées au démarrage**, avec un verrou PostgreSQL : rien ne casse si plusieurs pods démarrent ensemble.
- **Reprise après panne** : si un worker meurt en pleine tâche, un autre la reprend après la dernière
  étape enregistrée. Après un arrêt propre (SIGTERM), la reprise prend quelques secondes ; après un arrêt brutal,
  `JOB_TIMEOUT` + 10 s. Les étapes déjà faites ne sont pas refaites.
- **Logs** sur la sortie standard, collectés par Container Insights.

## Démonstration des pannes et de l'élasticité

`bash demo/pannes.sh <scénario>`, depuis une adresse autorisée sur l'API Kubernetes. Les tâches des scénarios
passent en simulé : aucun quota Gemini n'est consommé.

`etat` · `charge` (1 → 6 workers) · `hpa` (2 → 4 pods d'API) · `worker` · `worker-brutal` · `redis` · `api` ·
`noeud` · `base` · `maj-ratee` · `retablir`

Le tableau de bord Azure Monitor (lien : `terraform output tableau_de_bord` dans le dépôt d'infrastructure) montre
pendant ce temps les pods, les nœuds, la file des tâches et les avertissements Kubernetes.

## Organisation

- `backend/app/api.py` : routes HTTP, sondes, archivage des livrables approuvés
- `backend/app/worker.py` : exécution du graphe, reprise
- `backend/app/graphe.py` : le graphe LangGraph (superviseur → agent → relecture)
- `backend/app/agents.py` : les 6 agents (consignes, outils web, exemples)
- `backend/app/generation.py` : appels à Gemini, ou simulation
- `backend/app/stockage.py` : archives Blob, avec l'identité managée
- `backend/app/telemetrie.py` : Application Insights (OpenTelemetry)
- `backend/app/db.py` : tables `jobs` et `marque`
- `backend/app/config.py` : variables d'environnement
- `backend/tests/` : tests automatiques, sans réseau
- `frontend/src/` : `App.tsx` (en-tête, onglets, conversations), `Conversation.tsx` (chat), `ProfilMarque.tsx`, `Supervision.tsx`
- `k8s/` : chart Helm (application et Traefik)
- `deploiement/` : installation du chart dans AKS
- `demo/pannes.sh` : démonstration des pannes et de l'élasticité
- `docker-compose.yml` : les 5 services en local (db, redis, api, worker ×2, frontend)
- `.github/workflows/ci.yml` : CI de chaque changement, puis déploiement continu
