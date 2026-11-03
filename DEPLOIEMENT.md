# Déploiement de Simplmarket sur Azure

L'infrastructure est décrite par **Terraform**, l'application par des **manifestes Kubernetes**, et le tout est versionné dans **Git**. Une commande recrée l'environnement à l'identique.

## Démarrer

Prérequis : Azure CLI, Terraform, kubectl. Docker n'est pas nécessaire : les images sont construites dans le cluster.

```bash
az login
cp infrastructure/terraform.tfvars.example infrastructure/terraform.tfvars   # puis le compléter
bash azure/deploy.sh                                                         # ~15 min
```

Le script affiche l'adresse du site. L'identifiant est `admin`, et le mot de passe s'obtient avec :

```bash
terraform -chdir=infrastructure output -raw mot_de_passe_site
```

L'environnement n'existe que pendant qu'on s'en sert. En fin de séance :

```bash
bash azure/destroy.sh
```

| Commande | Rôle |
|---|---|
| `azure/deploy.sh` | Terraform, images, manifestes, vérification HTTPS. Relançable |
| `azure/destroy.sh` | Supprime tout sauf le state. `--avec-state` supprime aussi le state |
| `azure/stop.sh` et `start.sh` | Coupure courte, sans tout recréer |
| `azure/test-pannes.sh` | Démonstration des pannes et de l'élasticité, scénario par scénario |

L'API Kubernetes n'accepte que l'adresse IP de la personne qui déploie : après un changement de réseau, relancer `azure/deploy.sh`. Pour autoriser un coéquipier : `TF_VAR_ips_api_autorisees='["adresse1/32","adresse2/32"]' bash azure/deploy.sh`.

## Architecture

```
                 Internet
                    │  https://simplmarket-<suffixe>.belgiumcentral.cloudapp.azure.com
                    ▼
           Azure Load Balancer (sonde HTTP /ping) ── ports 80 et 443 uniquement
┌─ belgiumcentral ─ VNet 10.0.0.0/16 ─────────────────────────────────────────────┐
│ snet-aks 10.0.0.0/22 + NSG : seuls 80 et 443 entrent depuis Internet            │
│ AKS Free, D2as_v4, disque éphémère, zones 1-2-3, autoscaler 1 à 2 nœuds         │
│                                                                                 │
│  Traefik (HTTPS, Let's Encrypt) ─► frontend ×2 (nginx, mot de passe)            │
│                                      └─► api ×2..4 (HPA) ─► redis (AOF, ZRS)    │
│                                          worker ×1..6 (KEDA) ─┘                 │
│  NetworkPolicies : refus par défaut, seuls ces flux sont permis                 │
└───────────────────────────────────┬─────────────────────────────────────────────┘
                 peering VNet privé │ 5432/TLS (réseau Azure, jamais Internet)
┌─ francecentral ─ VNet 10.2.0.0/16 ┴─────────────────────────────────────────────┐
│ snet-db 10.2.0.0/24 + NSG : 5432 depuis snet-aks uniquement, le reste refusé    │
│ PostgreSQL flexible B1ms, sans IP publique, zone DNS privée, sauvegardes 7 j    │
└─────────────────────────────────────────────────────────────────────────────────┘
  ACR Basic (images versionnées par commit)    Key Vault (secrets, RBAC)
  Blob privé du state Terraform                Budget avec alertes à 50, 80 et 100 %
```

| Dossier | Contenu |
|---|---|
| `infrastructure/` | `provider.tf`, `backend.tf`, `variables.tf`, `main.tf`, `outputs.tf` |
| `infrastructure/modules/` | `network`, `storage` (ACR, PostgreSQL), `compute` (AKS), `secrets` (Key Vault) |
| `infrastructure/bootstrap/` | Le Blob du state : il doit exister avant le reste |
| `k8s/` | Namespace, secrets, Redis, API, workers, frontend, Traefik, autoscaling, PDB, NetworkPolicies |
| `azure/` | Scripts de déploiement et de démonstration |
| `.github/workflows/ci.yml` | Validation automatique |

## Les cours appliqués

### Cours 1 : introduction au cloud

| Notion | Dans le projet |
|---|---|
| Libre-service à la demande | Une commande crée tout l'environnement |
| Élasticité | HPA, KEDA et autoscaler de nœuds, testés (voir plus bas) |
| Service mesuré | Budget avec alertes par e-mail, tags `projet`, `owner`, `gere_par` |
| Responsabilité partagée | PaaS où Azure gère mieux que nous (PostgreSQL, ACR, Key Vault, plan de contrôle AKS), conteneurs pour le code |
| Organisation Azure | Abonnement, groupes de ressources (`rg-simplmarket`, `rg-simplmarket-tfstate`), ressources |
| Régions autorisées | Vérifiées sur les 5 régions de l'abonnement étudiant, voir ci-dessous |

Choix des régions, après avoir croisé les tailles de VM autorisées et les quotas de chaque famille :

| Région | Petite VM autorisée avec quota | PostgreSQL Burstable | Zones |
|---|---|---|---|
| **belgiumcentral** | **D2as_v4**, D2s_v4, DS2_v2… (4 vCPU) | pas de capacité | **1, 2, 3** |
| **francecentral** | aucune (seulement des v7, quota 0) | **disponible** | aucune pour cet abonnement |
| austriaeast | seulement des « Promo » v2, plus chères | disponible | 1, 2, 3 |
| italynorth, switzerlandnorth | aucune | non testé | – |

D'où l'application en Belgique et la base en France, reliées par un peering.

### Cours 2 : stockage

| Notion | Dans le projet |
|---|---|
| Bloc, fichier, objet | Bloc : disques de PostgreSQL, Redis et Traefik. Objet : Blob du state, images de l'ACR |
| Durabilité et disponibilité | Sauvegardes PostgreSQL 7 jours avec restauration à un instant donné (testée), 2 réplicas de l'API |
| Réplication | Disques Redis et Traefik en **ZRS** (3 zones), state et sauvegardes en LRS (les moins chers) |
| Cycle de vie | Anciennes versions du state en Cool après 7 jours, supprimées après 30 |
| Accès privé | Blob sans accès public, sans clé d'accès : uniquement l'identité Azure |

### Cours 3 : calcul

| Notion | Dans le projet |
|---|---|
| Choix du modèle | Conteneurs orchestrés (AKS), plus PaaS pour la base |
| Taille de VM | La série B (burstable) n'est autorisée dans aucune région : D2as_v4, la moins chère permise |
| Mise à l'échelle horizontale | CPU pour l'API, longueur de file pour les workers |
| Modèle de prix | Paiement à l'usage, environnement supprimé entre les séances |
| Dockerfile | Dépendances copiées d'abord pour le cache, `.dockerignore`, images sans root |
| Registre | ACR, images taguées par commit, sans compte admin |

### Cours 4 : réseau

| Notion | Dans le projet |
|---|---|
| VNet et sous-réseaux | 2 VNet, un sous-réseau par niveau, plages sans chevauchement |
| NSG et moindre privilège | Web seul vers `snet-aks`, 5432 seul vers `snet-db` depuis AKS, NetworkPolicies dans le cluster |
| Base non exposée | PostgreSQL sans IP publique, nom résolu par une zone DNS privée |
| Load balancer et sondes | Azure LB (L4) avec sonde HTTP `/ping`, Traefik (L7), sondes de vie et de disponibilité |
| DNS | Nom `*.cloudapp.azure.com`, l'IP brute ne sert pas le site |
| HTTPS | Certificat Let's Encrypt gratuit, HTTP redirigé vers HTTPS |
| Cache | Fichiers à empreinte en cache un an (URL versionnées), `index.html` jamais en cache |
| NAT Gateway | Non retenue : le load balancer gère déjà le trafic sortant, sans IP publique sur les nœuds |

### Cours 5 : cloud-native

| Notion | Dans le projet |
|---|---|
| Git | Branches `feature/`, commits courts, relecture avant fusion dans `main` |
| CI | GitHub Actions : Terraform (`fmt`, `validate`), tests, builds, recherche de secrets |
| Infrastructure as Code | Terraform déclaratif, modules, `terraform plan` vide après déploiement |
| State | Blob privé et chiffré, jamais dans Git, accès par identité Azure (`use_azuread_auth`) |

Les 12 facteurs :

| Facteur | Dans le projet |
|---|---|
| I. Codebase | Un seul dépôt Git, les images portent le numéro du commit |
| II. Dependencies | Versions épinglées (`requirements.txt`, `package-lock.json`, `.terraform.lock.hcl`) |
| III. Config | Variables d'environnement, secrets dans Key Vault, aucun identifiant dans le code |
| IV. Backing services | PostgreSQL, Redis et le modèle sont des adresses en configuration : Docker en local, Azure en production |
| V. Build, release, run | Image construite, puis configuration et version appliquées par les manifestes, puis exécution |
| VI. Processes | API et workers sans état, tout est dans PostgreSQL et Redis |
| VII. Port binding | Chaque service expose son port (8000, 8080, 9100) |
| VIII. Concurrency | Processus séparés, mis à l'échelle indépendamment |
| IX. Disposability | Démarrage rapide, SIGTERM géré : une tâche interrompue est reprise |
| X. Dev/prod parity | Mêmes images, mêmes versions de PostgreSQL et Redis en local et en production |
| XI. Logs | Sortie standard |
| XII. Admin processes | Tables créées au démarrage, avec un verrou pour plusieurs pods |

## Sécurité

| Sujet | Mesure |
|---|---|
| Accès au site | Mot de passe sur tout le site, API comprise, généré par Terraform |
| Transport | HTTPS partout, TLS obligatoire vers PostgreSQL |
| Routes internes | `/api/docs`, `/api/metrics`, `/api/ready`, `/api/health` renvoient 404 depuis Internet |
| Secrets | Key Vault en mode RBAC, AKS en lecture seule, le frontend ne voit que le fichier des mots de passe |
| Secrets de déploiement | `terraform.tfvars` exclu de Git, recherche automatique de secrets en CI |
| Adresses | Aucune IP publique, e-mail ou identifiant d'abonnement dans le dépôt : lus à l'exécution |
| Erreurs | Le détail d'une panne reste dans les journaux, jamais dans une réponse |
| API Kubernetes | Joignable uniquement depuis l'adresse de la personne qui déploie, liste vide refusée par Terraform |
| Conteneurs | Sans root, disque en lecture seule, capacités retirées, Pod Security « restricted » imposé |
| Correctifs | Kubernetes (`patch`) et images des nœuds (`NodeImage`) automatiques |

Limites assumées pour ce projet :

- **Redis sans mot de passe** : il n'est joignable que par l'API et les workers (NetworkPolicy testée).
- **Key Vault joignable depuis Internet**, protégé par l'authentification et les droits Azure : le limiter par IP compliquerait le déploiement éphémère.
- **Un seul compte sur le site** : suffisant pour une démonstration.
- **Let's Encrypt** limite à 5 certificats identiques par semaine, et chaque `destroy.sh` suivi de `deploy.sh` en consomme un. Au-delà, le site s'affiche avec une alerte de certificat. Pour une soutenance : déployer à l'avance, puis utiliser `stop.sh` et `start.sh`, qui gardent le certificat.

## Élasticité

| Niveau | Mécanisme | Plage | Déclencheur |
|---|---|---|---|
| API | HPA | 2 à 4 pods | CPU > 70 % |
| Workers | KEDA (scaler PostgreSQL) | 1 à 6 pods | tâches `en_attente` + `en_cours`, divisées par 5 |
| Nœuds | Cluster autoscaler | 1 à 2 VM | pods qui n'ont plus de place |

Pourquoi 6 workers au maximum : PostgreSQL B1ms accepte 50 connexions et chaque worker en ouvre jusqu'à 5. Le quota de l'abonnement limite aussi le cluster à 2 nœuds.

## Pannes et élasticité testées

Mesures des 2 et 3 novembre 2026 sur le cluster réel, reproductibles avec `bash azure/test-pannes.sh <scénario>`. Les tâches de ces scénarios passent par le générateur simulé pour ne consommer aucun quota. Un scénario interrompu remet le cluster en état à sa sortie, et `retablir` le fait à la main.

| Situation | Scénario | Résultat mesuré |
|---|---|---|
| Pic de 60 tâches | `charge` | KEDA monte à 6 workers, 60 tâches sur 60 terminées, retour à 1 worker 4 à 5 min après la dernière |
| Charge CPU sur l'API | `hpa` | De 2 à 4 pods en un peu plus de 2 min, 5 réponses 200 sur 5, retour à 2 pods en 6 min 30 |
| Plus de place sur le nœud | `ajout-noeud` | 2ᵉ nœud en 1 min, rendu 10 min après la fin du besoin, aucun échec du site (une requête toutes les 20 s) |
| Worker arrêté en plein travail (SIGTERM) | `worker` | 5 tâches reprises par un autre worker, 20 sur 20 terminées |
| Worker tué net (mémoire dépassée, `OOMKilled`) | `worker-brutal` | 5 tâches reprises après environ 70 s (`JOB_TIMEOUT` + 10 s), 10 sur 10 terminées |
| Redis redémarré, tâches en attente | `redis` | 97 clés avant et après, les 15 tâches terminées |
| Pod d'API supprimé | `api` | 15 réponses 200 sur 15 |
| Version qui ne démarre pas | `maj-ratee` | Les anciens pods continuent de servir (5 réponses 200 sur 5), retour arrière réussi |
| Perte de l'unique nœud (vidage) | `noeud` | Coupure d'environ 111 s, nouveau nœud créé seul, certificat conservé, 10 réponses 200 sur 10 ensuite |
| PostgreSQL arrêté | `base` | L'API sort de l'équilibrage sans redémarrer, erreur 504 immédiate, 5 réponses 200 sur 5 après la relance |
| Retour à un état passé de la base | `sauvegarde` | Copie restaurée à l'instant choisi : 62 tâches, alors que la base en contenait 67 |

| Opération | Résultat mesuré |
|---|---|
| `destroy.sh` | 7 min, 31 ressources supprimées, seul le groupe du state reste (avec `NetworkWatcherRG`, créé par Azure) |
| `deploy.sh` depuis zéro | 15 min, 31 ressources créées |
| Agents réels après ce déploiement | Audit SEO en 19 s et post LinkedIn en 10 s, du premier coup |
| `stop.sh` puis `start.sh` | Arrêt en 2 min, reprise en 7 min sur un nouveau nœud, certificat conservé, `terraform plan` vide |
| Changement d'adresse IP, puis `deploy.sh` | Accès rétabli en 6 min, une seule ressource modifiée |

La coupure de 111 s est le prix d'un seul nœud hors pics : Traefik n'a qu'un réplica et doit attendre le nouveau nœud. Quand un 2ᵉ nœud existe déjà, il s'y déplace en environ 21 s (mesuré).

### Ce que ces tests ont permis de corriger

| Défaut trouvé | Correction |
|---|---|
| Chaque redémarrage de Traefik passait `acme.json` en 660 : certificat ignoré, site en alerte jusqu'à une intervention manuelle | `fsGroupChangePolicy: OnRootMismatch` et stratégie `Recreate` |
| Cluster bloqué à 2 nœuds après un pic, à cause d'un pod système | `skip_nodes_with_system_pods` et `skip_nodes_with_local_storage` à `false` |
| Annotation `safe-to-evict` essayée sur Traefik : elle bloquait à son tour le retour à 1 nœud | Retirée : une coupure de 21 s coûte moins cher qu'un nœud allumé en permanence |
| Scénario interrompu : worker resté en simulé, donc de faux livrables | Remise en état automatique à la sortie |
| Requêtes bloquées quand la base est coupée | `proxy_connect_timeout 3s` : erreur 504 immédiate |
| `terraform plan` non vide juste après un déploiement | Point de service ajouté par Azure déclaré dans le code |

Trouvé en relisant `destroy.sh` : une liste vide d'adresses, valeur par défaut, ouvrait l'API Kubernetes à tout Internet. Terraform la refuse désormais (vérifié).

### Ce qui n'a pas été testé

- Une vraie panne de VM ou de zone : le scénario `noeud` la simule par un vidage.
- Un nouveau cycle complet depuis zéro après la déclaration du point de service : le plan vide est vérifié sur le cluster en place.
- Le changement de clé Gemini sur le cluster.
- L'affichage du site dans un navigateur (invite de mot de passe, CSP).
- La CI sur GitHub.

## Les agents IA (Gemini)

Les agents appellent **`gemini-3.5-flash-lite`** avec une clé sur l'**offre gratuite** de Google : aucune facturation.

| | Offre gratuite actuelle |
|---|---|
| Rédaction, choix de l'agent, relecture | Oui |
| Lecture d'une URL donnée dans la demande (ex. audit SEO) | Oui |
| Recherche Google | **Non** : refusée pour les modèles Gemini 3 (erreur 429) |

D'où le réglage `RECHERCHE_WEB: "false"` dans `k8s/01-configmap.yaml`. Les agents travaillent alors sans recherche, avec la consigne de ne pas inventer de source, de lien ni de chiffre récent. Chaque livrable concerné commence par un avertissement ajouté par le code, pour que la relecture ne puisse pas le retirer. Quand une demande contient une URL, le code demande à Gemini de lire la page d'abord, et la section « Sources » liste les pages réellement récupérées. L'agent Veille marché est le plus limité : il ne peut pas suivre l'actualité.

Pour avoir la recherche Google : activer la facturation sur le projet Google de la clé, passer `RECHERCHE_WEB` à `"true"` et relancer `deploy.sh`. Tarifs Google en novembre 2026 pour ce modèle : 0,30 $ par million de jetons en entrée, 2,50 $ en sortie, 5 000 recherches gratuites par mois puis 14 $ les 1 000. Sur l'offre gratuite, `gemini-2.5-flash` fait de la recherche Google (limite annoncée : 500 requêtes par jour), mais il a refusé la recherche et la lecture d'URL combinées (erreur 429), ce qui bloque l'agent SEO et l'agent Veille tels qu'ils sont configurés.

- **Changer la clé** : modifier `infrastructure/terraform.tfvars`, relancer `azure/deploy.sh`, attendre environ 2 min que Key Vault synchronise le Secret, puis `kubectl -n simplmarket rollout restart deploy/worker`.
- **Test de charge** : 20 tâches font environ 60 appels au modèle, ce qui dépasse les limites gratuites. `azure/test-pannes.sh` passe tout seul en simulé. À la main : `kubectl -n simplmarket set env deploy/worker GENERATEUR=simule`, puis `GENERATEUR-` pour revenir.
- **Limites de débit** : une erreur 429 ou 503 de Google n'est pas fatale. La tâche est retentée jusqu'à 5 fois, de plus en plus espacées.

## Coûts (prix officiels Azure, paiement à l'usage)

Le levier principal n'est pas le prix horaire, mais **le nombre d'heures allumées**.

| Ressource | Choix | $/jour si allumé |
|---|---|---|
| Plan de contrôle AKS | tier Free | 0 |
| Nœud AKS | 1 × D2as_v4 (0,104 $/h), le 2ᵉ seulement pendant les pics | 2,50 |
| Disque système | éphémère | 0 |
| Load Balancer Standard + 2 IP publiques | obligatoires pour être joignable | ~0,85 |
| PostgreSQL flexible | B1ms (0,019 $/h) + 32 Go | ~0,58 |
| ACR Basic, Key Vault, zone DNS, disques ZRS | | ~0,20 |
| **Total** | | **~4,10** |

| Mode | Ce qui reste facturé | Coût | Reprise |
|---|---|---|---|
| Allumé | tout | ~4,10 $/jour | – |
| `azure/stop.sh` | load balancer, IP, stockage, ACR (Azure relance seul PostgreSQL après 7 jours) | ~1 $/jour | `start.sh`, ~7 min |
| **`azure/destroy.sh` (recommandé)** | le Blob du state | quelques centimes par mois | `deploy.sh`, ~15 min |

Exemple : 9 séances de 3 h, avec `destroy.sh` après chaque séance, reviennent à environ **5 $ pour tout le projet**.

**Attention** : le compteur du budget Azure n'a affiché que 0,18 $ après 4 jours allumés, ce qui ne correspond pas aux prix ci-dessus. Le crédit restant se vérifie sur le portail plutôt que par les alertes.

Pourquoi ce n'est pas « presque gratuit » : un cluster Kubernetes managé demande au moins un nœud allumé et un load balancer. Une plateforme serverless (Azure Container Apps) serait quasi gratuite au repos, mais le projet prévoit AKS.

**Non retenus, pour le rapport coût/bénéfice de ce projet :**

| Option | Surcoût ≈ | Ce qu'elle apporterait |
|---|---|---|
| AKS tier Standard | +73 $/mois | SLA 99,95 % du plan de contrôle |
| PostgreSQL HA multi-zones (General Purpose) | +130 $/mois | Bascule automatique de la base |
| Azure Cache for Redis | +15 $/mois | Redis managé et répliqué |
| Azure Front Door | +35 $/mois | CDN mondial et pare-feu applicatif |
| NAT Gateway | +32 $/mois | IP de sortie dédiée |
| Container Insights | facturé au Go ingéré | Journaux centralisés |
| Nœuds Spot | – | Inutile : AKS exige au moins un nœud système classique, et il suffit |

## Workflow Git

GitHub Flow : `main` reste stable, chaque changement passe par une branche `feature/` et une relecture.

```bash
git checkout -b feature/ma-modification
git commit -m "feat: ..."          # commits courts, un sujet à la fois
git push -u origin feature/ma-modification
# Ouvrir une pull request : la CI doit être verte, un coéquipier relit, puis fusion dans main.
git tag v1.1.0                     # une version par livraison
```

À configurer sur GitHub : protéger `main`, et exiger la CI et une relecture avant la fusion.

## Vérifier

```bash
kubectl -n simplmarket get pods,hpa,scaledobject,ingress,pdb
kubectl -n simplmarket logs -l app=worker -f
bash azure/test-pannes.sh etat
```

## Reste à faire

- **Prometheus + Grafana** : partie de Mokhmad. Les NetworkPolicies autorisent déjà le namespace `monitoring`. Le nœud a 85 % de son CPU réservé : dimensionner petit pour ne pas forcer un 2ᵉ nœud permanent.
- **Déploiement continu** : partie de Mokhmad. L'API Kubernetes n'accepte que l'adresse de la personne qui déploie, donc GitHub Actions devra passer par `az aks command invoke`, et le cluster devra être allumé.
- **Pousser le dépôt sur GitHub** : la CI n'a encore jamais tourné sur GitHub. Les étapes Terraform, tests et build ont été exécutées en local ; le build Docker et Gitleaks le seront au premier envoi.
