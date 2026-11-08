# Simplmarket

Une agence marketing animée par des agents IA. On écrit une demande dans une interface de chat
(« rédige la newsletter de novembre », « audite notre site », « prépare une campagne Google Ads »…)
et l'agence renvoie un livrable prêt à l'emploi.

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
- On peut poursuivre une conversation (« ajoute une version Instagram ») et **approuver** un livrable.

```
navigateur ──> frontend (nginx) ──/api──> api (FastAPI) ──> PostgreSQL (tâches, étapes, marque)
                                              │
                                              └──> Redis (file ARQ) ──> worker ×N (LangGraph) ──> API Gemini ou Claude
```

Par défaut la génération est **simulée** (gratuite, livrables types), pratique pour développer et pour
les tests de charge. Avec `GENERATEUR=gemini` ou `GENERATEUR=claude`, chaque agent appelle réellement le modèle.

## Lancer en local

Prérequis : Docker Desktop.

```bash
cp .env.example .env          # optionnel : par défaut la génération est simulée (gratuite)
docker compose up --build -d
```

- Interface : http://localhost:8080
- API : http://localhost:8000 (documentation interactive sur `/docs`)
- Logs des workers : `docker compose logs -f worker`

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

Tests : `cd backend && .venv/Scripts/pytest` (aucun accès réseau).

## Déploiement sur Azure

Tout est décrit par du code et se déploie avec une seule commande : **[DEPLOIEMENT.md](DEPLOIEMENT.md)** explique
l'architecture, la mise en place, la sécurité, les coûts et le lien avec chaque cours.

```bash
cd infrastructure
terraform apply      # réseau, base, registre, cluster, images, application, supervision
terraform destroy    # supprime tout en fin de séance
```

## Répartition du travail cloud

La répartition ci-dessous est le plan de départ du projet. Tout est fait et déployé par Terraform, y compris
Prometheus + Grafana et le déploiement continu (GitHub Actions). Reste la démo, avec `demo/pannes.sh`.

### Mehdi : déploiement sur AKS

1. Créer le registre **ACR** et y pousser les deux images (`backend`, `frontend`) avec un tag par version.
2. Créer le cluster **AKS** et le relier à l'ACR.
3. Fournir **PostgreSQL** (Azure Database for PostgreSQL, serveur flexible) et **Redis**
   (Azure Cache for Redis, ou un Deployment Redis dans le cluster).
4. Écrire les manifestes Kubernetes :
   - Deployment + Service `api` (2 réplicas, sondes `/health` et `/ready`) ;
   - Deployment `worker` (même image, commande `arq app.worker.WorkerSettings`) ;
   - Deployment + Service `frontend` (variable `API_URL` vers le Service `api`) ;
   - Ingress exposant le frontend ;
   - ConfigMap pour les variables, Secret (ou Key Vault) pour `ANTHROPIC_API_KEY` et le mot de passe PostgreSQL ;
   - `requests` / `limits` CPU et mémoire sur chaque conteneur.
5. Vérifier en mode simulé que l'interface fonctionne de bout en bout, puis passer `GENERATEUR=claude`.

**Livrable** : l'application accessible par une URL publique, et les manifestes dans `k8s/`.

### Mokhmad : mise à l'échelle, supervision et automatisation

1. Installer **KEDA** et créer le ScaledObject des workers sur la requête PostgreSQL
   (voir « Mise à l'échelle des workers »), avec un minimum de 1 et un maximum de 10 workers.
   Ajouter un HPA sur le CPU pour l'`api`.
2. Installer **Prometheus + Grafana**, collecter `/metrics` (api) et `:9100/metrics` (worker),
   et construire un tableau de bord : tâches en file, tâches finies par agent, durée des étapes, reprises.
3. Écrire le pipeline **GitHub Actions** : à chaque push sur `main`, construire les images,
   les pousser dans l'ACR et mettre à jour les Deployments.
4. Préparer la **démo** (voir « Scénario de démo ») : test de charge, montée en charge des workers,
   suppression d'un pod pendant le traitement.

**Livrable** : workers qui s'adaptent à la charge, tableau de bord Grafana, déploiement automatique.

### Ordre de travail

Mehdi commence par l'ACR et le cluster ; Mokhmad prépare en parallèle le pipeline GitHub Actions et le
tableau de bord en local (`docker compose`, métriques sur `localhost:8000/metrics`). Dès que l'application
tourne sur AKS, Mokhmad y installe KEDA, Prometheus et Grafana.

## Contrat avec l'équipe cloud

### Images

| Image | Dossier | Commande | Port |
|---|---|---|---|
| backend (API) | `backend/` | par défaut (`uvicorn app.api:app --host 0.0.0.0 --port 8000`) | 8000 |
| backend (worker) | même image | `arq app.worker.WorkerSettings` | 9100 (métriques) |
| frontend | `frontend/` | par défaut (nginx, sans root) | 8080 |

L'API et le worker partagent la même image : un seul build, deux Deployments.

### Variables d'environnement

| Variable | Utilisée par | Défaut | Rôle |
|---|---|---|---|
| `DATABASE_URL` | api, worker | **obligatoire** | **Secret** : connexion PostgreSQL (pilote `asyncpg` obligatoire) |
| `REDIS_URL` | api, worker | `redis://localhost:6379/0` | File d'attente |
| `GENERATEUR` | worker | `simule` | `simule` (gratuit), `gemini` ou `claude` |
| `GEMINI_API_KEY` | worker | vide | **Secret** : `infrastructure/terraform.tfvars`, mis dans un Secret Kubernetes par Terraform |
| `MODELE_GEMINI` | worker | `gemini-3.5-flash-lite` | Modèle Gemini utilisé |
| `RECHERCHE_WEB` | worker | `true` | `false` sur l'offre gratuite de Gemini : pas de recherche Google, mais lecture des URL données |
| `ANTHROPIC_API_KEY` | worker | vide | **Secret** : seulement en local, le déploiement Azure utilise Gemini |
| `MODELE` | worker | `claude-opus-5-5` | `claude-haiku-5-5` est bien moins cher pour les tests de charge |
| `EFFORT` | worker | `medium` | `low`, `medium` ou `high` |
| `DUREE_ETAPE_SIMULEE` | worker | `3` | Secondes pour l'étape de l'agent en mode simulé (superviseur : 1/3, relecture : 1/2) |
| `JOB_TIMEOUT` | worker | `600` | Au-delà, une tâche est considérée comme perdue et reprise ailleurs (un agent avec recherche web peut prendre plusieurs minutes) |
| `JOBS_PAR_WORKER` | worker | `5` | Tâches traitées en parallèle par un worker |
| `API_URL` | frontend | `http://api:8000` | Adresse de l'API vue depuis nginx (le Service Kubernetes) |

### Routes de l'API

| Route | Rôle |
|---|---|
| `POST /jobs` | `{demande, agent: "auto"\|"contenu"\|"seo"\|"ads"\|"veille"\|"social"\|"reporting", conversation_id?}` → 202 |
| `GET /jobs/{id}` · `POST /jobs/{id}/approuver` | État d'une tâche · validation humaine |
| `POST /jobs/lot` | `{nombre}` : test de charge |
| `GET /conversations` · `GET /conversations/{id}` · `DELETE /conversations/{id}` | Fils de discussion |
| `GET /agents` | Catalogue des agents |
| `GET /marque` · `PUT /marque` | Profil de marque |

### Sondes et métriques

Ces routes restent internes au cluster : nginx renvoie 404 sur `/api/health`, `/api/ready`, `/api/metrics` et
`/api/docs`, et seul le namespace `monitoring` peut joindre les métriques directement.

| Route | Service | Usage |
|---|---|---|
| `GET /health` | api | Sonde de vie (`livenessProbe`) : répond dès que le processus tourne |
| `GET /ready` | api | Sonde de disponibilité (`readinessProbe`) : 503 si PostgreSQL ou Redis est injoignable |
| `GET /metrics` | api | Prometheus : `jobs_crees_total{agent}` |
| `:9100/metrics` | worker | Prometheus : `etapes_executees_total{etape}`, `jobs_finis_total{statut,agent}`, `jobs_repris_total`, `duree_etape_secondes` |
| `GET /healthz` | frontend | Sonde nginx |

L'API expose aussi `jobs_en_file` : les tâches en attente ou en cours, la mesure que suit KEDA.

### Garanties de l'appli

- **Aucun état local** : tout est dans PostgreSQL et Redis. On peut lancer autant de copies de l'API
  et du worker qu'on veut, et en tuer n'importe laquelle.
- **Tables créées au démarrage** (verrou PostgreSQL, sans risque si plusieurs pods démarrent ensemble).
  L'API et le worker attendent jusqu'à 30 s que la base réponde.
- **Reprise après panne** : si un worker meurt en pleine tâche, un autre la reprend après la dernière
  étape enregistrée. Arrêt propre (SIGTERM, `kubectl delete pod`) : ARQ remet la tâche en file, reprise en quelques secondes.
  Arrêt brutal (nœud perdu) : reprise après `JOB_TIMEOUT` + 10 s.
  Les étapes du graphe déjà faites (superviseur, agent) ne sont pas refaites : pas de double facturation Claude.
- **Logs** sur la sortie standard.

### Mise à l'échelle des workers (KEDA)

La file ARQ n'est pas une simple liste Redis : utilisez plutôt le scaler **PostgreSQL** de KEDA avec

```sql
SELECT COUNT(*) FROM jobs WHERE statut IN ('en_attente', 'en_cours')
```

et `targetQueryValue` égal à `JOBS_PAR_WORKER` (5).

## Scénario de démo

Sur le cluster, `bash demo/pannes.sh` déroule tous ces scénarios et d'autres, sans consommer de quota Gemini.
À la main, passer d'abord en simulé : `kubectl -n simplmarket set env deploy/worker GENERATEUR=simule`.

1. Onglet **Supervision**, cliquer sur **Test de charge · 20 tâches** (réparties sur les 6 agents) :
   chaque ligne montre le pod qui a fait chaque étape.
2. Pendant le traitement : `kubectl delete pod <un-worker>` (en local : `docker stop pilote-agence-worker-1`).
   Un arrêt brutal (`docker kill`, nœud perdu) ne reprend qu'après `JOB_TIMEOUT` :
   mettre `JOB_TIMEOUT=60` en mode simulé pour le montrer.
   Les tâches touchées affichent « reprise ×1 » : leurs premières étapes portent le nom du pod supprimé,
   les suivantes celui du pod qui a pris le relais.
3. Avec KEDA, le nombre de workers monte pendant le test de charge puis redescend.

## Organisation

- `backend/app/api.py` : routes HTTP, sondes, métriques
- `backend/app/worker.py` : exécution du graphe, reprise, métriques du worker
- `backend/app/graphe.py` : le graphe LangGraph (superviseur → agent → relecture)
- `backend/app/agents.py` : les 6 agents (consignes, outils web, exemples)
- `backend/app/generation.py` : appels à Gemini ou Claude (outils serveur, repli en cas de refus) ou simulation
- `backend/app/db.py` : tables `jobs` et `marque` (l'ancienne table de la v1 est renommée `jobs_v1`)
- `backend/app/config.py` : variables d'environnement
- `frontend/src/` : `App.tsx` (en-tête, onglets, conversations), `Conversation.tsx` (chat), `ProfilMarque.tsx`, `Supervision.tsx`
- `backend/tests/` : tests automatiques, sans réseau
- `docker-compose.yml` : les 5 services (db, redis, api, worker ×2, frontend)
- `infrastructure/` : tout le déploiement en Terraform (modules `network`, `storage`, `compute`, `app`)
- `k8s/` : le chart Helm de l'application, installé par Terraform
- `demo/pannes.sh` : démonstration des pannes et de l'élasticité
- `.github/workflows/ci.yml` : validation de chaque changement, puis déploiement continu
