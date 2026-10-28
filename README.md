# Pilote agence marketing

Projet pilote du cours de cloud computing : un générateur de contenus marketing asynchrone,
pensé pour Kubernetes (AKS). C'est la version réduite de l'agence marketing multi-agents :
les trois étapes du worker (recherche → rédaction → relecture) deviendront les agents LangGraph.

Un utilisateur saisit un sujet et un format (post LinkedIn, tweet, email). L'API enregistre la tâche
et la met en file. Un worker la traite étape par étape et enregistre après chaque étape le nom du pod
qui l'a exécutée. Le frontend interroge l'API toutes les 2 secondes.

```
navigateur ──> frontend (nginx) ──/api──> api (FastAPI) ──> PostgreSQL (tâches, étapes)
                                              │
                                              └──> Redis (file ARQ) ──> worker ×N ──> API Claude (optionnel)
```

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
| `DUREE_ETAPE_SIMULEE` | worker | `3` | Secondes par étape en mode simulé |
| `JOB_TIMEOUT` | worker | `120` | Au-delà, une tâche est considérée comme perdue et reprise ailleurs |
| `JOBS_PAR_WORKER` | worker | `5` | Tâches traitées en parallèle par un worker |
| `API_URL` | frontend | `http://api:8000` | Adresse de l'API vue depuis nginx (le Service Kubernetes) |

### Sondes et métriques

| Route | Service | Usage |
|---|---|---|
| `GET /health` | api | Sonde de vie (`livenessProbe`) : répond dès que le processus tourne |
| `GET /ready` | api | Sonde de disponibilité (`readinessProbe`) : 503 si PostgreSQL ou Redis est injoignable |
| `GET /metrics` | api | Prometheus : `jobs_crees_total` |
| `:9100/metrics` | worker | Prometheus : `etapes_executees_total`, `jobs_finis_total`, `jobs_repris_total`, `duree_etape_secondes` |
| `GET /healthz` | frontend | Sonde nginx |

### Garanties de l'appli

- **Aucun état local** : tout est dans PostgreSQL et Redis. On peut lancer autant de copies de l'API
  et du worker qu'on veut, et en tuer n'importe laquelle.
- **Tables créées au démarrage** (verrou PostgreSQL, sans risque si plusieurs pods démarrent ensemble).
  L'API et le worker attendent jusqu'à 30 s que la base réponde.
- **Reprise après panne** : si un worker meurt en pleine tâche, un autre la reprend après la dernière
  étape enregistrée. Arrêt propre (SIGTERM, `kubectl delete pod`) : ARQ remet la tâche en file, reprise en quelques secondes.
  Arrêt brutal (nœud perdu) : reprise après `JOB_TIMEOUT` + 10 s.
- **Logs** sur la sortie standard.

### Mise à l'échelle des workers (KEDA)

La file ARQ n'est pas une simple liste Redis : utilisez plutôt le scaler **PostgreSQL** de KEDA avec

```sql
SELECT COUNT(*) FROM jobs WHERE statut IN ('en_attente', 'en_cours')
```

et `targetQueryValue` égal à `JOBS_PAR_WORKER` (5).

## Scénario de démo

1. Cliquer sur **Test de charge (20 tâches)** : les pastilles de couleur montrent quel pod a fait chaque étape.
2. Pendant le traitement : `kubectl delete pod <un-worker>` (ou `docker compose kill` sur un worker en local).
   Les tâches touchées affichent « reprise ×1 » : leurs premières étapes portent le nom du pod supprimé,
   les suivantes celui du pod qui a pris le relais.
3. Avec KEDA, le nombre de workers monte pendant le test de charge puis redescend.

## Organisation

- `backend/app/api.py` : routes HTTP, sondes, métriques
- `backend/app/worker.py` : traitement des tâches, reprise, métriques du worker
- `backend/app/generation.py` : les trois étapes (simulées ou par l'API Claude)
- `backend/app/db.py` : table `jobs`
- `backend/app/config.py` : variables d'environnement
- `frontend/src/App.tsx` : l'interface ; `frontend/src/api.ts` : appels à l'API
- `docker-compose.yml` : les 5 services (db, redis, api, worker ×2, frontend)
