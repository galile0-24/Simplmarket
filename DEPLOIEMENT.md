# Déploiement de Simplmarket sur Azure (AKS)

Tout se crée avec un script Azure CLI, sans passer par le portail. On peut le relancer, et il s'arrête proprement.

**Mode d'emploi économique : l'environnement est éphémère.** Il n'existe que pendant qu'on s'en sert.

```bash
az login
bash azure/deploy.sh          # début de séance : crée tout (~15 min), même URL à chaque fois
bash azure/test-pannes.sh     # démo : charge, pannes, élasticité
bash azure/destroy.sh         # fin de séance : supprime tout -> 0 $ jusqu'à la prochaine fois
```

Pour une coupure courte, `bash azure/stop.sh` éteint le calcul (~1 $/jour) et `bash azure/start.sh` rallume en ~5 min. Pour une pause de quelques jours, `bash azure/pause.sh` supprime le cluster mais garde la base et les images (~0,30 $/jour) ; reprise avec `deploy.sh`.

Nouvelle version de l'application : augmenter `TAG` dans `azure/config.sh`, puis `bash azure/deploy.sh`. Les images sont reconstruites puis déployées progressivement, sans coupure.

## Architecture

```
                 Internet
                    │  http://simplmarket-<suffixe>.belgiumcentral.cloudapp.azure.com  (DNS Azure)
                    ▼
           Azure Load Balancer (IP publique, sonde de santé HTTP /ping)
┌─ belgiumcentral ── VNet 10.0.0.0/16 ┼─────────────────────────────────────────────┐
│ snet-aks 10.0.0.0/22   AKS (tier Free, D2as_v4 disque éphémère, zones 1-2-3, 1→2 nœuds)
│   Ingress Traefik ─► frontend ×2 ─► api ×2..4 (HPA) ─► redis (AOF, disque ZRS)
│                                                  worker ×1..6 (KEDA) ─┘           │
│        NetworkPolicies Cilium : refus par défaut, seuls ces flux sont permis      │
└───────────────────────────────────┬───────────────────────────────────────────────┘
                 peering VNet privé │ 5432/TLS (réseau Azure, jamais Internet)
┌─ francecentral ── VNet 10.2.0.0/16┴───────────────────────────────────────────────┐
│ snet-db 10.2.0.0/24  NSG : 5432 depuis snet-aks uniquement, le reste refusé       │
│   PostgreSQL flexible B1ms, SANS IP publique, sauvegardes 7 j                      │
└───────────────────────────────────────────────────────────────────────────────────┘
   Zone DNS privée agence-db.postgres.database.azure.com reliée aux deux VNet
   ACR Basic (images versionnées)      Key Vault (secrets, lus par l'identité managée d'AKS)
   Budget avec alertes à 50 / 80 / 100 %       Tags projet / owner sur toutes les ressources
```

| Fichier | Rôle |
|---|---|
| `azure/config.sh` | Noms, région, tailles, quotas |
| `azure/deploy.sh` | Infrastructure + images + manifestes |
| `azure/build-images.sh` | Images : ACR Tasks, sinon Docker local, sinon Kaniko dans AKS |
| `k8s/00` à `k8s/03` | Namespace (Pod Security), ConfigMap, secrets Key Vault (CSI), StorageClass ZRS |
| `k8s/10` à `k8s/50` | Redis, api, worker, frontend, contrôleur Traefik, Ingress |
| `azure/pause.sh`, `stop.sh`, `start.sh`, `destroy.sh` | Maîtrise des coûts entre les séances |
| `k8s/60` à `k8s/80` | HPA + KEDA, PodDisruptionBudgets, NetworkPolicies |

## Les cours appliqués

**Introduction au cloud (cours 1)**
- *Libre-service à la demande* : une commande crée tout l'environnement.
- *Élasticité* : la capacité suit la charge sur trois niveaux, détaillés plus bas.
- *Service mesuré* : un budget avec alertes, et des tags `projet`/`owner` pour retrouver les coûts.
- *Modèles de service* : PaaS là où Azure gère mieux que nous (PostgreSQL, ACR, Key Vault, plan de contrôle AKS), conteneurs pour le code.
- **Choix de la région** : Azure for Students autorise 5 régions. Pour choisir, on a vérifié dans chacune les tailles de VM autorisées *et* le quota de leur famille :

  | Région | Petite VM autorisée avec quota | Zones |
  |---|---|---|
  | francecentral | aucune (seulement des v7, quota 0) | aucune pour cet abonnement |
  | **belgiumcentral** | **D2as_v4**, D2s_v4, DS2_v2… (4 vCPU) | **1, 2, 3** |
  | austriaeast | seulement des « Promo » v2, plus chères | 1, 2, 3 |
  | italynorth, switzerlandnorth | aucune | – |

  On retient `belgiumcentral`, voisine de la France (latence équivalente), avec 3 zones de disponibilité.

**Stockage (cours 2)**
- *Durabilité* : sauvegardes PostgreSQL automatiques sur 7 jours, avec restauration à un instant donné.
- *Redondance* : la file Redis est sur un disque **ZRS** (répliqué dans 3 zones). Si Redis redémarre dans une autre zone, il retrouve ses données.
- Stockage PostgreSQL à croissance automatique : pas d'arrêt si le disque se remplit.

**Calcul (cours 3)**
- Conteneurs : une image par composant, taguée par version (`v1`, `v2`…, jamais `latest`). Azure for Students refuse ACR Tasks (builds dans Azure). `azure/build-images.sh` construit donc avec Docker en local s'il est disponible (`docker build / tag / push`, comme au TP 3), sinon **avec Kaniko dans le cluster AKS** : le code source est envoyé à un pod qui construit l'image sans démon Docker et la pousse dans l'ACR avec un jeton temporaire. Le déploiement ne dépend ainsi d'aucun outil installé sur le poste. En CI, GitHub Actions construit sur les machines de GitHub.
- Taille de VM : on aurait pris la série **B (burstable)**, faite pour une charge faible avec des pics et la moins chère, mais l'abonnement étudiant ne l'autorise dans aucune de ses régions. On prend donc **D2as_v4** (usage général, 2 vCPU AMD, 8 Go), la moins chère des tailles permises. Ses 8 Go laissent de la place pour Prometheus/Grafana sur un seul nœud.
- **Disque système éphémère** : il est placé sur le cache local de la VM, ce qui le rend gratuit et plus rapide. Par défaut, AKS met un disque Premium de 128 Go à ~22 $/mois par nœud. Les nœuds ne gardent aucun état, puisque tout est dans PostgreSQL, Redis (disque ZRS) et l'ACR.
- **Un seul nœud hors pics** : on a mesuré les réservations CPU. Le nginx de l'extension « app routing » d'AKS réservait 500m de CPU à lui seul (non modifiable), plus que toute l'application (210m), et obligeait à garder 2 nœuds. On l'a remplacé par **Traefik** (50m), qui tient sur 1 nœud. Le 2ᵉ nœud ne s'allume que pendant les pics (autoscaler).
- **Réservations mémoire** : AKS réserve de la mémoire en proportion du nombre de pods possibles par nœud (250 par défaut). Avec `--max-pods 60`, qui suffit largement, environ 1 Go de plus reste disponible pour l'application, ce qui retarde l'ajout d'un 2ᵉ nœud.
- **Autoscaler réglé pour l'économie** : un nœud inutile est rendu au bout de 5 min au lieu de 10.
- *Mise à l'échelle horizontale* sur les critères vus en cours : CPU pour l'api, longueur de file pour les workers.
- **Paiement à l'usage poussé au bout** : l'environnement entier se recrée en ~15 min. PostgreSQL et AKS, les deux étapes longues, sont créés en parallèle. On le supprime donc après chaque séance au lieu de le laisser tourner.

**Réseau (cours 4)**
- **VNet** avec un sous-réseau par niveau (application / données). Les deux niveaux sont dans deux régions : `belgiumcentral` n'avait plus de capacité PostgreSQL Burstable (B1ms et B2s refusés dans les 3 zones), alors on a placé la base en `francecentral`. Un **peering VNet** relie les deux réseaux par le réseau privé d'Azure. Coût quasi nul (~0,02 $/Go), quelques ms de latence, et la base est dans un autre datacenter que l'application.
- **NSG** sur le sous-réseau de la base : port 5432 accepté depuis le sous-réseau AKS seulement, tout le reste refusé.
- **Moindre privilège** dans le cluster : NetworkPolicies `Internet → Ingress → frontend → api → redis` et `worker → redis`, tout le reste refusé.
- **Base jamais exposée à Internet** : PostgreSQL n'a pas d'IP publique et son nom est résolu par une zone DNS privée.
- **Load balancer + sondes de santé** : Azure LB (L4, sonde HTTP `/ping` sur Traefik) puis Ingress Traefik (L7). Côté application : `startupProbe`, `livenessProbe /health` (redémarre le pod) et `readinessProbe /ready` (retire le pod du trafic si la base ou Redis ne répond plus).
- **DNS** : un nom `*.cloudapp.azure.com` plutôt qu'une IP brute.
- **Cache / CDN** : les fichiers produits par Vite ont une empreinte dans leur nom (URL versionnées), nginx les sert avec `Cache-Control: immutable` pendant un an, et `index.html` n'est jamais mis en cache.

**Sécurité**
- Les secrets ne sont ni dans le code, ni dans Git, ni dans les manifestes : ils sont dans **Key Vault** (mode RBAC). AKS les lit avec une identité managée en **lecture seule**, avec rotation automatique.
- ACR sans compte admin : AKS tire les images avec son identité (`--attach-acr`).
- Conteneurs non-root, système de fichiers en lecture seule, capacités Linux retirées, `seccomp`, Pod Security « baseline ».
- TLS obligatoire vers PostgreSQL (`ssl=require`).
- Mises à jour de sécurité automatiques : correctifs Kubernetes (`patch`) et images des nœuds (`NodeImage`).

## Élasticité

| Niveau | Mécanisme | Plage | Déclencheur |
|---|---|---|---|
| api | HPA | 2 → 4 pods | CPU > 70 % |
| worker | KEDA (scaler PostgreSQL) | 1 → 6 pods | tâches `en_attente` + `en_cours` / 5 |
| nœuds | Cluster autoscaler AKS | 1 → 2 VM | pods qui n'ont plus de place |

Pourquoi 6 workers au maximum (et non 10) : PostgreSQL B1ms accepte **50 connexions**, et chaque worker en ouvre jusqu'à 5 (`JOBS_PAR_WORKER`). 6 × 5 plus l'api restent en dessous. De plus, le quota étudiant (4 vCPU pour la famille DASv4) limite le cluster à 2 nœuds. Pour aller au-delà, il faudrait PostgreSQL General Purpose (pooler PgBouncer intégré) et une hausse de quota.

## Scénarios de panne

| Panne | Ce qui se passe | Démo |
|---|---|---|
| Worker arrêté proprement (mise à jour, réduction d'échelle) | SIGTERM : ARQ remet la tâche en file, un autre worker reprend à la dernière étape enregistrée. Pas de double appel à Claude. | `test-pannes.sh worker` |
| Worker tué brutalement / nœud perdu | La tâche est reprise après `JOB_TIMEOUT` + 10 s (mettre `JOB_TIMEOUT=60` pour la démo). | `test-pannes.sh worker-brutal` |
| Pod api tué | Le 2e réplica sert le trafic, le pod est recréé. | `test-pannes.sh api` |
| Redis redémarre | File persistée (AOF chaque seconde) sur disque ZRS : aucune tâche perdue. | `test-pannes.sh redis` |
| Nœud indisponible / zone perdue | Pods recréés ailleurs, PDB respectés. L'autoscaler crée au besoin un nœud, dans n'importe laquelle des 3 zones. Le disque ZRS de Redis peut être rattaché dans chacune. | `test-pannes.sh noeud` |
| PostgreSQL injoignable | `/ready` répond 503 : le pod sort de l'équilibrage sans être tué, puis revient tout seul. | — |
| Mise à jour défectueuse | Rolling update `maxUnavailable: 0` : les anciens pods restent tant que les nouveaux ne sont pas prêts. Retour arrière : `kubectl -n simplmarket rollout undo deploy/api`. | — |
| Pic de charge | KEDA ajoute des workers, puis l'autoscaler un nœud. Tout redescend 2 min après le pic. | `test-pannes.sh charge` |
| Perte de données / erreur humaine | Restauration PostgreSQL à un instant donné (`az postgres flexible-server restore`). | — |
| Dépassement de budget | Alertes e-mail à 50 / 80 / 100 % du budget mensuel. | — |

## Coûts (prix officiels Azure, paiement à l'usage)

Le principe du cloud est de payer à l'usage (cours 1 et 3). Le levier principal n'est donc pas le prix horaire, mais **le nombre d'heures allumées**.

**Allumé** :

| Ressource | Choix | $/heure | $/jour |
|---|---|---|---|
| Plan de contrôle AKS | tier Free | 0 | 0 |
| Nœud AKS | 1 × D2as_v4 (0,104 $/h), 2ᵉ seulement pendant les pics | 0,104 | 2,50 |
| Disque système | éphémère | 0 | 0 |
| Load Balancer Standard + 2 IP publiques | obligatoires pour être joignable | ~0,035 | ~0,85 |
| PostgreSQL flexible | B1ms (0,019 $/h) + 32 Go | ~0,024 | ~0,58 |
| ACR Basic, Key Vault, zone DNS, disque Redis | | ~0,008 | ~0,20 |
| **Total** | | **~0,17** | **~4,10** |

Avant optimisation, il fallait **~8 $/jour** : 2 nœuds imposés par le nginx managé, et des disques Premium de 128 Go.

**Éteint, selon la durée de la pause** :

| Mode | Ce qui reste facturé | Coût | Reprise |
|---|---|---|---|
| `stop.sh` | load balancer, IP, stockage, ACR | ~1 $/jour | `start.sh`, ~5 min |
| `pause.sh` | stockage PostgreSQL, ACR | ~0,30 $/jour | `deploy.sh`, ~10 min |
| **`destroy.sh` (recommandé)** | **rien** | **0 $** | `deploy.sh`, ~15 min |

Exemple : 9 séances de 3 h, avec `destroy.sh` après chaque séance, reviennent à 27 h × 0,17 $ ≈ **5 $ pour tout le projet**, sur 100 $ de crédits. Le budget d'alerte est réglé à 10 $/mois, pour être prévenu dès 5 $ si un environnement a été oublié allumé.

**Choix de la VM, vérifié de façon exhaustive** : on a croisé, dans les 5 régions autorisées, toutes les tailles sans restriction (≥ 2 vCPU et ≥ 4 Go, minimum d'AKS), le quota disponible et les prix officiels. Aucune série B ni VM ARM n'est autorisée sur l'abonnement. La moins chère possible est D2as_v4 en `belgiumcentral`, à 0,104 $/h.

Pourquoi ce n'est pas « presque gratuit » comme une petite VM d'offre gratuite : un cluster Kubernetes managé demande au moins un nœud allumé et un load balancer. Sur AWS, EKS facture même 0,10 $/h rien que pour le plan de contrôle, alors que le tier Free d'AKS l'offre. Une plateforme serverless (Azure Container Apps, qui s'arrête à zéro sans trafic) serait quasi gratuite au repos, mais le projet impose AKS.

**Volontairement non retenus (coût / bénéfice pour ce projet)**

| Option | Surcoût ≈ | Ce qu'elle apporterait |
|---|---|---|
| AKS tier Standard | +73 $/mois | SLA 99,95 % du plan de contrôle |
| PostgreSQL HA multi-zones (General Purpose) | +130 $/mois | Bascule automatique de la base en cas de perte d'une zone |
| Azure Cache for Redis | +15 $/mois | Redis managé et répliqué |
| Azure Front Door (CDN + WAF) | +35 $/mois | Cache mondial, HTTPS managé, pare-feu applicatif |
| Container Insights / Log Analytics | facturé au Go ingéré | Logs centralisés. Remplacé par Prometheus + Grafana dans le cluster |
| Nœuds Spot pour les workers | quota Spot limité sur l'abonnement étudiant, et un 2e pool de nœuds dépasserait le quota vCPU | −60 à −90 % sur le calcul des workers, qui tolèrent l'interruption |

## Les agents IA (Gemini)

Les agents appellent **`gemini-3.5-flash-lite`** avec une clé sur l'**offre gratuite** de Google : aucune facturation.

| | Offre gratuite actuelle |
|---|---|
| Rédaction, choix de l'agent, relecture | Oui |
| Lecture d'une URL donnée dans la demande (ex. audit SEO) | Oui |
| Recherche Google | **Non** : refusée pour les modèles Gemini 3 (erreur 429) |

D'où le réglage `RECHERCHE_WEB: "false"` dans `k8s/01-configmap.yaml`. Les agents travaillent alors sans recherche, avec la consigne de ne pas inventer de source, de lien ni de chiffre récent, et de signaler ce qui reste à vérifier. L'agent Veille marché est le plus limité : il ne peut pas suivre l'actualité. Chaque livrable concerné commence par un avertissement ajouté par le code, pour que la relecture ne puisse pas le retirer. Quand une demande contient une URL, le code demande à Gemini de lire la page d'abord, et la section « Sources » liste les pages réellement récupérées (ou signale une page non lue).

Pour avoir la recherche Google : activer la facturation sur le projet Google de la clé, puis passer `RECHERCHE_WEB` à `"true"` et relancer `deploy.sh`. Tarifs Google en novembre 2026 pour ce modèle : 0,30 $ par million de jetons en entrée, 2,50 $ en sortie, 5 000 recherches gratuites par mois puis 14 $ les 1 000. Sur l'offre gratuite, `gemini-2.5-flash` fait de la recherche Google (limite annoncée : 500 requêtes par jour), mais il a refusé la recherche et la lecture d'URL combinées (erreur 429), ce qui bloque l'agent SEO et l'agent Veille tels qu'ils sont configurés.

Bonnes pratiques :
- **La clé** vit dans `azure/.state` (exclu de Git) et dans Key Vault, jamais dans le code ni les manifestes. Pour la changer : `GEMINI_API_KEY=nouvelle-clé bash azure/deploy.sh`, puis `kubectl -n simplmarket rollout restart deploy/worker`.
- **Test de charge** : 20 tâches font environ 60 appels au modèle, ce qui dépasse les limites de l'offre gratuite. Pour la démo d'élasticité, passer d'abord en simulé : `kubectl -n simplmarket set env deploy/worker GENERATEUR=simule` (retour : `GENERATEUR-` à la place de `GENERATEUR=simule`).
- **Limites de débit** : une erreur 429 ou 503 de Google n'est pas fatale. La tâche est retentée jusqu'à 5 fois, de plus en plus espacées.

## Vérifier

```bash
kubectl -n simplmarket get pods,hpa,scaledobject,ingress,pdb
kubectl -n simplmarket logs -l app=worker -f
curl http://simplmarket-<suffixe>.belgiumcentral.cloudapp.azure.com/api/ready
```
