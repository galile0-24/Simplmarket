# Déploiement de Simplmarket sur Azure

Tout est décrit par du code et se déploie avec **une seule commande** : `terraform apply` crée le réseau, la base,
le registre, le cluster, construit les images, installe l'application et la supervision. `terraform destroy` supprime tout.

## Mise en place

Prérequis : Azure CLI et Terraform. Docker n'est pas nécessaire : les images sont construites dans le cluster.
kubectl ne sert qu'à observer et à la démonstration des pannes (`az aks install-cli`).

**Une seule fois**, le stockage privé du state (TP 5, partie 3). Remplacer `<suffixe>` par le sien, et reporter le
nom du compte dans `infrastructure/backend.tf` :

```bash
az group create -n rg-simplmarket-tfstate -l belgiumcentral
az storage account create -n sttfsimplmarket<suffixe> -g rg-simplmarket-tfstate --sku Standard_LRS --allow-shared-key-access false --allow-blob-public-access false --min-tls-version TLS1_2
az storage container create -n tfstate --account-name sttfsimplmarket<suffixe> --auth-mode login
az role assignment create --role "Storage Blob Data Contributor" --assignee "$(az ad signed-in-user show --query id -o tsv)" --scope "$(az storage account show -n sttfsimplmarket<suffixe> --query id -o tsv)"
```

Puis copier `infrastructure/terraform.tfvars.example` en `infrastructure/terraform.tfvars` et le compléter.
Ce fichier contient la clé Gemini : il est exclu de Git.

**À chaque séance :**

```bash
cd infrastructure
terraform init       # la première fois seulement
terraform apply      # ~10 min depuis zéro
terraform destroy    # en fin de séance : plus rien n'est facturé, sauf le state (quelques centimes par mois)
```

`terraform output` donne l'adresse du site, la commande de connexion de kubectl et l'accès à Grafana.

L'API Kubernetes n'accepte que l'adresse IP de la personne qui lance Terraform : après un changement de réseau,
relancer `terraform apply`, qui met l'autorisation à jour en quelques minutes. Pour un coéquipier :
`ips_api_supplementaires` dans `terraform.tfvars`.

Pause courte, sans tout recréer (le certificat et les données sont gardés) :

```bash
az aks stop -g rg-simplmarket -n aks-simplmarket
az postgres flexible-server stop -g rg-simplmarket -n pg-simplmarket-fr-<suffixe>
```

Reprise : les mêmes commandes avec `start`, la base d'abord. Azure relance seul une base arrêtée depuis 7 jours.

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
│  traefik      Traefik (HTTPS, Let's Encrypt)                                    │
│  simplmarket  frontend ×2 ─► api ×2..4 (HPA) ─► redis (AOF, disque ZRS)         │
│               worker ×1..6 (KEDA) ─┘   NetworkPolicies : refus par défaut       │
│  monitoring   Prometheus ─► Grafana (non exposé)                                │
│  build        Kaniko : construit les images et les pousse dans l'ACR            │
└───────────────────────────────────┬─────────────────────────────────────────────┘
                 peering VNet privé │ 5432/TLS (réseau Azure, jamais Internet)
┌─ francecentral ─ VNet 10.2.0.0/16 ┴─────────────────────────────────────────────┐
│ snet-db 10.2.0.0/24 + NSG : 5432 depuis snet-aks uniquement, le reste refusé    │
│ PostgreSQL flexible B1ms, sans IP publique, zone DNS privée, sauvegardes 7 j    │
└─────────────────────────────────────────────────────────────────────────────────┘
  ACR Basic (images versionnées par l'empreinte de leur code)   Budget : alertes à 50, 80 et 100 %
  Blob privé du state Terraform
```

| Fichier | Contenu |
|---|---|
| `infrastructure/provider.tf`, `backend.tf`, `variables.tf`, `main.tf`, `outputs.tf` | La structure du TP 5 |
| `infrastructure/modules/network` | VNet, sous-réseaux, NSG, peering, zone DNS privée |
| `infrastructure/modules/storage` | Registre (ACR) et PostgreSQL |
| `infrastructure/modules/compute` | Cluster AKS |
| `infrastructure/modules/app` | Secret, construction des images, Traefik, application, Prometheus et Grafana |
| `k8s/` | Chart Helm de l'application : `values.yaml` porte la configuration, `templates/` les manifestes |
| `demo/pannes.sh` | Démonstration des pannes et de l'élasticité |
| `.github/workflows/ci.yml` | Validation de chaque changement, puis déploiement continu |

Les images sont construites par **Kaniko**, dans le cluster : l'abonnement étudiant refuse ACR Tasks, et rien ne
dépend de Docker sur le poste. Terraform envoie le code (sans ce qu'exclut le `.dockerignore`), et la version d'une
image est l'empreinte de son code : une image n'est reconstruite que si son code change, et Kubernetes ne
redéploie que ce qui a changé.

## Les cours appliqués

### Cours et TP 1 : introduction au cloud

| Notion | Dans le projet |
|---|---|
| Libre-service à la demande | `terraform apply` crée tout l'environnement, `terraform destroy` le supprime |
| Élasticité | HPA, KEDA et autoscaler de nœuds, testés (voir plus bas) |
| Service mesuré | Budget avec alertes par e-mail, tags `projet`, `owner` et `gere_par` |
| Responsabilité partagée | PaaS quand Azure le gère mieux (PostgreSQL, ACR, plan de contrôle AKS), conteneurs pour le code |
| Régions autorisées | Vérifiées sur les 5 régions de l'abonnement étudiant, voir ci-dessous |
| Script de déploiement et de nettoyage (TP 1) | Remplacés par Terraform, qui fait les deux |

| Région | Petite VM autorisée avec quota | PostgreSQL Burstable | Zones |
|---|---|---|---|
| **belgiumcentral** | **D2as_v4**, D2s_v4, DS2_v2… (4 vCPU) | pas de capacité | **1, 2, 3** |
| **francecentral** | aucune (seulement des v7, quota 0) | **disponible** | aucune pour cet abonnement |
| austriaeast | seulement des « Promo » v2, plus chères | disponible | 1, 2, 3 |
| italynorth, switzerlandnorth | aucune | non testé | – |

D'où l'application en Belgique et la base en France, reliées par un peering.

### Cours et TP 2 : stockage

| Notion | Dans le projet |
|---|---|
| Bloc, fichier, objet | Bloc : disques de PostgreSQL, Redis et Traefik. Objet : Blob du state, images de l'ACR |
| Conteneur privé | Blob du state sans accès public et sans clé : uniquement l'identité Azure |
| Réplication | Disques de Redis et de Traefik en **ZRS** (3 zones), state et sauvegardes en LRS (les moins chers) |
| Durabilité | Sauvegardes PostgreSQL 7 jours, restauration à un instant donné testée |
| Accès limité dans le temps et la portée (SAS) | Même idée pour le registre : un jeton qui ne peut qu'écrire les deux images de l'application |

### Cours et TP 3 : calcul

| Notion | Dans le projet |
|---|---|
| VM, conteneur, serverless, PaaS | Conteneurs orchestrés (AKS) pour le code, PaaS pour la base |
| Taille de VM | La série B n'est autorisée dans aucune région : D2as_v4, la moins chère permise |
| Dockerfile | Dépendances copiées d'abord (cache), `.dockerignore`, images sans root |
| Registre | ACR, sans compte admin : AKS tire les images avec son identité |
| Mise à l'échelle | CPU pour l'API, longueur de file pour les workers, nœuds selon la place |

### Cours et TP 4 : réseau

| Notion | Dans le projet |
|---|---|
| VNet et sous-réseaux | 2 VNet, un sous-réseau par niveau, plages sans chevauchement |
| NSG | Web seul vers `snet-aks`, 5432 seul vers `snet-db` depuis AKS, tout le reste refusé |
| Base non exposée | PostgreSQL sans IP publique, nom résolu par une zone DNS privée |
| Load balancer et sonde | Azure Load Balancer avec sonde HTTP `/ping`, Traefik derrière |
| DNS | Nom `*.cloudapp.azure.com` sur l'IP du load balancer ; l'IP brute ne sert pas le site |
| HTTPS | Certificat Let's Encrypt gratuit, HTTP redirigé vers HTTPS |
| NAT | Non retenu : le load balancer gère déjà la sortie, sans IP publique sur les nœuds |

### Cours et TP 5 : cloud-native

| Notion | Dans le projet |
|---|---|
| Git | Branches `feature/`, commits courts, fusion dans `main` après relecture |
| Terraform | `provider.tf`, `variables.tf`, `main.tf`, `outputs.tf`, modules `network`, `storage`, `compute`, `app` |
| State | Blob privé (`backend.tf`), jamais dans Git, accès par identité Azure (`use_azuread_auth`) |
| CI | GitHub Actions : `terraform fmt` et `validate`, tests, build du frontend, recherche de secrets |
| CD | Après la CI, `terraform apply` à chaque fusion dans `main` |

Les 12 facteurs :

| Facteur | Dans le projet |
|---|---|
| I. Codebase | Un seul dépôt Git, une version d'image par état du code |
| II. Dependencies | Versions épinglées : `requirements.txt`, `package-lock.json`, `.terraform.lock.hcl`, versions des charts |
| III. Config | Variables d'environnement : ConfigMap pour la configuration, Secret pour les clés |
| IV. Backing services | PostgreSQL, Redis et le modèle sont des adresses en configuration : Docker en local, Azure en production |
| V. Build, release, run | Kaniko construit, Helm publie une version (configuration + image), Kubernetes l'exécute |
| VI. Processes | API et workers sans état : tout est dans PostgreSQL et Redis |
| VII. Port binding | Chaque service expose son port (8000, 8080, 9100) |
| VIII. Concurrency | Processus séparés, mis à l'échelle indépendamment |
| IX. Disposability | Démarrage rapide, SIGTERM géré : une tâche interrompue est reprise |
| X. Dev/prod parity | Mêmes images, mêmes versions de PostgreSQL et Redis en local et en production |
| XI. Logs | Sortie standard |
| XII. Admin processes | Tables créées au démarrage, avec un verrou pour plusieurs pods |

## Sécurité

| Sujet | Mesure |
|---|---|
| Transport | HTTPS partout, TLS obligatoire vers PostgreSQL |
| Routes internes | `/api/docs`, `/api/metrics`, `/api/ready`, `/api/health` renvoient 404 depuis Internet |
| Secrets | Dans `terraform.tfvars` (exclu de Git), le state (Blob privé) et un Secret Kubernetes, jamais dans le code |
| Recherche de secrets | Gitleaks à chaque changement, dans la CI |
| Adresses | Aucune IP publique, e-mail ou identifiant d'abonnement dans le dépôt |
| API Kubernetes | Joignable uniquement depuis l'adresse de la personne qui lance Terraform ; une liste vide est refusée |
| Registre | Pas de compte admin ; la construction n'a qu'un jeton d'écriture sur les deux images |
| Conteneurs | Sans root, disque en lecture seule, capacités retirées, Pod Security « restricted » imposé |
| Réseau interne | NetworkPolicies : refus par défaut, seuls les flux nécessaires sont ouverts |
| Supervision | Grafana n'est pas exposé sur Internet, mot de passe généré par Terraform |
| Correctifs | Kubernetes (`patch`) et images des nœuds (`NodeImage`) mis à jour automatiquement |
| Déploiement continu | Connexion à Azure par OIDC, sans mot de passe stocké dans GitHub, avec des droits minimaux |

Limites assumées pour ce projet :

- **Site sans mot de passe** : n'importe qui ayant l'adresse peut lancer des agents, et donc consommer le quota
  gratuit de Gemini. Choix de simplicité pour la démonstration.
- **Redis sans mot de passe** : seuls l'API et les workers peuvent le joindre (NetworkPolicy testée).
- **Espace `build` en Pod Security « baseline »** : Kaniko a besoin de root pour construire une image.
- **Certificat client pour Terraform** : AKS garde ses comptes locaux. L'authentification Entra ID serait plus
  stricte, mais demande des droits d'annuaire que l'abonnement étudiant n'accorde pas toujours.
- **Let's Encrypt** délivre 5 certificats identiques par semaine, et chaque `destroy` suivi d'un `apply` en consomme
  un. Pour une soutenance : déployer à l'avance, puis faire une pause courte, qui garde le certificat.

## Élasticité

| Niveau | Mécanisme | Plage | Déclencheur |
|---|---|---|---|
| API | HPA | 2 à 4 pods | CPU > 70 % |
| Workers | KEDA (scaler PostgreSQL) | 1 à 6 pods | tâches non terminées, 5 par worker |
| Nœuds | Autoscaler d'AKS | 1 à 2 VM | pods qui n'ont plus de place |

6 workers au maximum : PostgreSQL B1ms accepte 50 connexions et chaque worker en ouvre jusqu'à 5. Le quota de
l'abonnement limite aussi le cluster à 2 nœuds.

## Pannes et élasticité testées

Mesures du 8 novembre 2026 sur le cluster réel, reproductibles avec `bash demo/pannes.sh <scénario>`. Les tâches de
ces scénarios passent par le générateur simulé pour ne consommer aucun quota. Un scénario interrompu remet le
cluster en état à sa sortie, et `retablir` le fait à la main.

| Situation | Scénario | Résultat mesuré |
|---|---|---|
| Pic de 60 tâches | `charge` | KEDA monte de 1 à 6 workers en 50 s, 60 tâches sur 60, retour à 1 worker 4 min 30 après |
| Charge CPU sur l'API | `hpa` | De 2 à 4 pods en moins de 2 min, 5 réponses 200 sur 5, retour à 2 pods en 6 min 40 |
| Worker arrêté en plein travail (SIGTERM) | `worker` | 5 tâches reprises par un autre worker, 20 sur 20 terminées |
| Worker tué net (mémoire dépassée, `OOMKilled`) | `worker-brutal` | 5 tâches reprises après 72 s (`JOB_TIMEOUT` + 10 s), 10 sur 10 terminées |
| Perte de l'unique nœud (vidage) | `noeud` | Coupure de 135 s, nouveau nœud créé seul dans une autre zone, certificat conservé, retour à 1 nœud 12 min après |
| PostgreSQL arrêté | `base` | L'API sort de l'équilibrage sans redémarrer, erreur 504 immédiate, 5 réponses 200 sur 5 après la relance |
| Traefik redémarré | – | Certificat conservé, `acme.json` toujours en 600 |
| VM de l'unique nœud mise hors tension d'un coup, sans arrêt du système | – | Site coupé 3 min ; nouvelle VM créée seule dans une autre zone, les 6 pods replacés, sans aucune intervention |
| Clé Gemini changée dans `terraform.tfvars` | – | Les workers redémarrent seuls avec la nouvelle clé ; une clé invalide fait échouer l'agent en 5 s avec un message propre, la bonne le remet en marche (10 s) |

| Opération | Résultat mesuré |
|---|---|
| `terraform apply` depuis zéro | 40 ressources en 8 min, puis `terraform plan` vide |
| Modification du code du backend, puis `terraform apply` | Seule l'image backend est reconstruite (3 min), puis redéployée |
| Agents réels | Audit SEO en 16 s et post LinkedIn en 9 s, du premier coup |
| Site dans un navigateur | Les 3 onglets s'affichent, sur ordinateur et sur mobile, sans erreur dans la console |
| Tableau de bord | Les 8 panneaux alimentés pendant une charge |
| `terraform destroy` | 40 ressources supprimées en 8 min ; seul reste le groupe du state |
| `terraform apply` juste après | Tout recréé en 10 min, `terraform plan` vide, certificat et agents opérationnels |
| Fusion dans `main` (déploiement continu) | `terraform apply` par GitHub Actions en 6 min, dont 2 min d'attente le temps qu'Azure autorise le runner |

Mesures des 2 et 3 novembre, sur la même application déployée par scripts :
- **Redis redémarré :** 97 clés avant et après, les 15 tâches en attente terminées.
- **Pod d'API supprimé :** 15 réponses 200 sur 15.
- **Version qui ne démarre pas :** les anciens pods ont servi, et le retour arrière a réussi.
- **Restauration :** une copie de la base à un instant passé contenait 62 tâches, alors que la base en avait 67.
- **Pause :** arrêt en 2 min, reprise en 7 min avec le certificat conservé.

Les coupures de 135 s (vidage) et de 3 min (VM éteinte) sont le prix d'un seul nœud hors pics : Traefik n'a qu'un réplica et attend le nouveau nœud.
Quand un 2ᵉ nœud existe déjà, il s'y déplace en environ 20 s.

### Ce que ces tests ont permis de corriger

| Défaut trouvé | Correction |
|---|---|
| Chaque redémarrage de Traefik passait `acme.json` en 660 : certificat ignoré, site en alerte | `fsGroupChangePolicy: OnRootMismatch` et stratégie `Recreate` |
| Le TLS déclaré par l'Ingress remplaçait celui du point d'entrée : aucun certificat n'était demandé | Résolveur Let's Encrypt nommé sur l'Ingress |
| Cluster bloqué à 2 nœuds après un pic, à cause d'un pod système | `skip_nodes_with_system_pods` et `skip_nodes_with_local_storage` à `false` |
| Scénario interrompu : worker resté en simulé, donc de faux livrables | Remise en état automatique à la sortie |
| Requêtes bloquées quand la base est coupée | `proxy_connect_timeout 3s` : erreur 504 immédiate |
| `terraform plan` non vide juste après un déploiement | Point de service ajouté par Azure déclaré dans le code |
| Premières tâches d'un pod invisibles dans Grafana | Séries de métriques créées à zéro au démarrage |
| Le cache de pytest entrait dans l'empreinte du backend : image reconstruite à chaque déploiement depuis GitHub | `.pytest_cache/` exclu par le `.dockerignore` |
| Une liste vide d'adresses ouvrait l'API Kubernetes à tout Internet | Refusée par Terraform |

### Ce qui n'a pas été testé

- La panne d'une zone entière, qui demanderait Azure Chaos Studio. Avec un seul nœud, elle revient à perdre la VM, testé
  ci-dessus. PostgreSQL, sans haute disponibilité, ne survivrait pas à la perte de sa zone : il faudrait le restaurer
  depuis ses sauvegardes, testées elles aussi.

## Supervision

```bash
terraform -chdir=infrastructure output -raw kubectl | bash     # connexion de kubectl
kubectl -n monitoring port-forward svc/grafana 3000:80          # puis http://localhost:3000
terraform -chdir=infrastructure output -raw mot_de_passe_grafana
```

Le tableau de bord « Simplmarket » montre :
- les tâches en file ;
- les pods prêts ;
- les tâches terminées par agent ;
- les échecs ;
- les reprises après une panne ;
- la durée des étapes ;
- les requêtes HTTPS ;
- le CPU par pod.

Prometheus ne collecte que les pods annotés `prometheus.io/scrape` (api, workers, Traefik) et le CPU des
conteneurs. Il garde 2 jours d'historique, sans disque : l'historique repart de zéro si son pod change de nœud.

## Les agents IA (Gemini)

Les agents appellent `gemini-3.5-flash-lite` avec une clé sur l'**offre gratuite** de Google : aucune facturation.

- **Ce qui marche en gratuit :** rédaction, choix de l'agent, relecture et lecture d'une URL donnée dans la demande (audit SEO).
- **Ce qui ne marche pas :** la recherche Google, refusée en gratuit pour Gemini 3 (erreur 429). D'où `RECHERCHE_WEB: "false"` dans `k8s/values.yaml`. Les livrables concernés commencent alors par un avertissement ajouté par le code.
- **Changer la clé :** modifier `gemini_api_key` dans `terraform.tfvars`, puis lancer `terraform apply`. L'empreinte du Secret change, et les pods redémarrent seuls pour relire la clé.
- **Limites de débit :** 20 tâches font environ 60 appels, au-delà des limites gratuites. Une erreur 429 ou 503 est retentée jusqu'à 5 fois. `demo/pannes.sh` passe tout seul en simulé.

## Déploiement continu

Le job `deploy` de la CI lance `terraform apply` à chaque fusion dans `main`, une fois les autres jobs verts, et
seulement si l'environnement est allumé : après un `terraform destroy`, une fusion ne recrée rien et ne coûte rien.
Il reste désactivé tant que la variable du dépôt `DEPLOIEMENT_CONTINU` ne vaut pas `true`.

Le job autorise d'abord l'adresse du runner sur l'API Kubernetes (`apply` limité au cluster), puis lance l'`apply`
complet, en réessayant le temps qu'Azure applique cette adresse (environ 2 min). Elle reste autorisée jusqu'au
prochain `terraform apply` lancé depuis un poste, qui ne garde que l'adresse de ce poste.

GitHub se connecte à Azure par OIDC, sans mot de passe stocké, avec une identité managée qui n'accepte que la
branche `main` de ce dépôt. Une identité managée plutôt qu'une application Entra ID : l'annuaire de l'école interdit
aux étudiants d'en créer. Elle vit dans le groupe du state, que `terraform destroy` ne touche pas. Ses droits sont
réduits au nécessaire :

| Droit | Pourquoi |
|---|---|
| Contributor sur l'abonnement | Créer et modifier les ressources, y compris le groupe de ressources |
| Role Based Access Control Administrator, limité au rôle AcrPull | Terraform donne au cluster le droit de tirer les images ; cette identité ne peut donner ni retirer aucun autre rôle |
| Storage Blob Data Contributor sur le compte du state | Lire et écrire le state |

Mise en place, une fois. GitHub présente un sujet qui contient les numéros du compte et du dépôt
(ils ne changent pas, même après un renommage) : le message d'erreur d'Azure le donne en entier s'il diffère.

```bash
ABO=$(az account show --query id -o tsv)
az identity create -g rg-simplmarket-tfstate -n id-github-simplmarket -l francecentral
SP=$(az identity show -g rg-simplmarket-tfstate -n id-github-simplmarket --query principalId -o tsv)
az identity federated-credential create -g rg-simplmarket-tfstate --identity-name id-github-simplmarket -n main --issuer https://token.actions.githubusercontent.com --subject "repo:galile0-24@182034199/Simplmarket@1437237014:ref:refs/heads/main" --audiences api://AzureADTokenExchange
az role assignment create --assignee-object-id "$SP" --assignee-principal-type ServicePrincipal --role Contributor --scope "/subscriptions/$ABO"
az role assignment create --assignee-object-id "$SP" --assignee-principal-type ServicePrincipal --role "Role Based Access Control Administrator" --scope "/subscriptions/$ABO" --condition-version 2.0 --condition "((!(ActionMatches{'Microsoft.Authorization/roleAssignments/write'})) OR (@Request[Microsoft.Authorization/roleAssignments:RoleDefinitionId] ForAnyOfAnyValues:GuidEquals {7f951dda-4ed3-4680-a7ca-43fe172d538d})) AND ((!(ActionMatches{'Microsoft.Authorization/roleAssignments/delete'})) OR (@Resource[Microsoft.Authorization/roleAssignments:RoleDefinitionId] ForAnyOfAnyValues:GuidEquals {7f951dda-4ed3-4680-a7ca-43fe172d538d}))"
az role assignment create --assignee-object-id "$SP" --assignee-principal-type ServicePrincipal --role "Storage Blob Data Contributor" --scope "$(az storage account show -n sttfsimplmarketwolxoj --query id -o tsv)"
```

Puis, dans GitHub (Settings > Secrets and variables > Actions) :
- **secrets :** `AZURE_CLIENT_ID` (le `clientId` de l'identité managée), `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `EMAIL_ALERTE`, `GEMINI_API_KEY`, et `IPS_API`, l'adresse de l'équipe, par exemple `["203.0.113.10/32"]` ;
- **variables :** `SUFFIXE`, `OWNER` et `DEPLOIEMENT_CONTINU`.

## Coûts (prix officiels Azure, paiement à l'usage)

Le levier principal n'est pas le prix horaire, mais **le nombre d'heures allumées**.

| Ressource | Choix | $/jour si allumé |
|---|---|---|
| Plan de contrôle AKS | tier Free | 0 |
| Nœud AKS | 1 × D2as_v4 (0,104 $/h), le 2ᵉ seulement pendant les pics | 2,50 |
| Disque système | éphémère | 0 |
| Load Balancer Standard + 2 IP publiques | obligatoires pour être joignable | ~0,85 |
| PostgreSQL flexible | B1ms (0,019 $/h) + 32 Go | ~0,58 |
| ACR Basic, zone DNS privée, disques ZRS de Redis et Traefik | | ~0,20 |
| Prometheus et Grafana | dans le cluster, sur le même nœud | 0 |
| **Total** | | **~4,10** |

| Mode | Ce qui reste facturé | Coût | Reprise |
|---|---|---|---|
| Allumé | tout | ~4,10 $/jour | – |
| Pause (`az aks stop`, `az postgres flexible-server stop`) | load balancer, IP, disques, ACR | ~1,20 $/jour | quelques minutes |
| **`terraform destroy` (recommandé)** | le Blob du state | quelques centimes par mois | `terraform apply` |

Exemple : 9 séances de 3 h, avec `terraform destroy` après chaque séance, reviennent à environ **5 $ pour tout le projet**.

Le compteur du budget Azure n'a affiché que 0,18 $ après 4 jours allumés, ce qui ne correspond pas aux prix
ci-dessus : le crédit restant se vérifie sur le portail plutôt que par les alertes.

Non retenus, pour le rapport coût/bénéfice de ce projet :

| Option | Surcoût ≈ | Ce qu'elle apporterait |
|---|---|---|
| AKS tier Standard | +73 $/mois | SLA 99,95 % du plan de contrôle |
| PostgreSQL HA multi-zones (General Purpose) | +130 $/mois | Bascule automatique de la base |
| Azure Cache for Redis | +15 $/mois | Redis managé et répliqué |
| Azure Front Door | +35 $/mois | CDN mondial et pare-feu applicatif |
| NAT Gateway | +32 $/mois | IP de sortie dédiée |
| Azure Monitor (Prometheus et Grafana managés) | facturé à l'usage | Supervision sans rien à héberger |

## Workflow Git

GitHub Flow : `main` reste stable, chaque changement passe par une branche `feature/` et une relecture.

```bash
git checkout -b feature/ma-modification
git commit -m "feat: ..."
git push -u origin feature/ma-modification
# Pull request : la CI doit être verte, un coéquipier relit, puis fusion dans main (et déploiement continu).
```

À configurer sur GitHub : protéger `main`, et exiger la CI et une relecture avant la fusion.
