# Pilote agence marketing

Projet du cours de cloud computing : une agence marketing IA multi-agents, inspirée de
[Siesta AI Marketing](https://siesta.ai/solutions/marketing), pensée pour Kubernetes (AKS).

L'utilisateur discute avec l'agence dans une interface de chat. Chaque demande passe par un graphe
**LangGraph** exécuté par les workers :

```
superviseur ──> un des 6 agents ──> relecture
                ├─ Contenu       articles, newsletters, posts
                ├─ SEO           audit d'URL (lecture web), mots-clés, correctifs
                ├─ Publicité     campagnes Google / Meta / LinkedIn Ads
                ├─ Veille marché concurrents, tendances (recherche web, sources citées)
                ├─ Réseaux       calendrier éditorial, posts par plateforme
                └─ Reporting     synthèse de KPI à partir de chiffres collés
```

Le superviseur choisit l'agent (ou l'utilisateur l'impose). Les agents utilisent le **profil de marque**
comme contexte et l'historique de la conversation pour les demandes de suivi. Le livrable peut ensuite
être **approuvé** par un humain. Les agents SEO et Veille utilisent les outils serveur de Claude
(`web_search`, `web_fetch`) : aucun connecteur externe à configurer.

```
navigateur ──> frontend (nginx) ──/api──> api (FastAPI) ──> PostgreSQL (tâches, étapes, marque)
                                              │
                                              └──> Redis (file ARQ) ──> worker ×N (LangGraph) ──> API Claude
```

Par défaut la génération est **simulée** (gratuite, livrables types) : idéal pour les tests de charge.
Avec `GENERATEUR=claude`, chaque agent appelle réellement Claude.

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
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt
.venv/Scripts/uvicorn app.api:app --reload --port 8000     # terminal 1
.venv/Scripts/arq app.worker.WorkerSettings                # terminal 2
cd ../frontend && npm install && npm run dev               # terminal 3 : http://localhost:5173
```

## Contrat avec l'équipe cloud

### Images

| Image | Dossier | Commande | Port |
|---|---|---|---|
| backend (API) | `backend/` | par défaut (`uvicorn app.api:app --host 0.0.0.0 --port 8000`) | 8000 |
| backend (worker) | même image | `arq app.worker.WorkerSettings` | 9100 (métriques) |
| frontend | `frontend/` | par défaut (nginx) | 80 |

L'API et le worker partagent la même image : un seul build, deux Deployments.

### Variables d'environnement

| Variable | Utilisée par | Défaut | Rôle |
|---|---|---|---|
| `DATABASE_URL` | api, worker | `postgresql+asyncpg://agence:agence@localhost:5432/agence` | Connexion PostgreSQL (pilote `asyncpg` obligatoire) |
| `REDIS_URL` | api, worker | `redis://localhost:6379/0` | File d'attente |
| `GENERATEUR` | worker | `simule` | `simule` (gratuit) ou `claude` |
| `ANTHROPIC_API_KEY` | worker | vide | **Secret** : à mettre dans Key Vault ou un Secret Kubernetes |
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

| Route | Service | Usage |
|---|---|---|
| `GET /health` | api | Sonde de vie (`livenessProbe`) : répond dès que le processus tourne |
| `GET /ready` | api | Sonde de disponibilité (`readinessProbe`) : 503 si PostgreSQL ou Redis est injoignable |
| `GET /metrics` | api | Prometheus : `jobs_crees_total{agent}` |
| `:9100/metrics` | worker | Prometheus : `etapes_executees_total{etape}`, `jobs_finis_total{statut,agent}`, `jobs_repris_total`, `duree_etape_secondes` |
| `GET /healthz` | frontend | Sonde nginx |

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

1. Page **Supervision cloud**, cliquer sur **Test de charge (20 tâches)** (réparties sur les 6 agents) : les pastilles de couleur montrent quel pod a fait chaque étape.
2. Pendant le traitement : `kubectl delete pod <un-worker>` (ou `docker compose kill` sur un worker en local).
   (`docker compose stop` en local : un `docker kill` simule un nœud perdu et ne reprend qu'après `JOB_TIMEOUT`,
   mettre `JOB_TIMEOUT=60` en mode simulé pour cette démo.)
   Les tâches touchées affichent « reprise ×1 » : leurs premières étapes portent le nom du pod supprimé,
   les suivantes celui du pod qui a pris le relais.
3. Avec KEDA, le nombre de workers monte pendant le test de charge puis redescend.

## Organisation

- `backend/app/api.py` : routes HTTP, sondes, métriques
- `backend/app/worker.py` : exécution du graphe, reprise, métriques du worker
- `backend/app/graphe.py` : le graphe LangGraph (superviseur → agent → relecture)
- `backend/app/agents.py` : les 6 agents (consignes, outils web, exemples)
- `backend/app/generation.py` : appels à Claude (outils serveur, repli en cas de refus) ou simulation
- `backend/app/db.py` : tables `jobs` et `marque` (l'ancienne table de la v1 est renommée `jobs_v1`)
- `backend/app/config.py` : variables d'environnement
- `frontend/src/` : `App.tsx` (en-tête, onglets, conversations), `Conversation.tsx` (chat), `ProfilMarque.tsx`, `Supervision.tsx`
- `docker-compose.yml` : les 5 services (db, redis, api, worker ×2, frontend)
