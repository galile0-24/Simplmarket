#!/usr/bin/env bash
# Déploie Simplmarket sur Azure, de zéro, avec la CLI (infrastructure décrite par du code, relançable).
#   fournisseurs -> RG + budget -> réseau (2 VNet + peering + NSG) -> ACR -> zone DNS privée
#   -> PostgreSQL ET AKS créés en parallèle (~8 min au lieu de ~15) -> Key Vault -> images -> manifestes k8s/
# Chaque étape saute ce qui existe déjà : on peut relancer le script après une erreur.
#
# Mode d'emploi économique (environnement éphémère) :
#   début de séance : bash azure/deploy.sh    (~15 min)
#   fin de séance   : bash azure/destroy.sh   (0 $ ensuite)
#
# Variantes : TAG=v2 bash azure/deploy.sh                 (nouvelle version des images, déploiement progressif)
#             GEMINI_API_KEY=... bash azure/deploy.sh   (change la clé : gardée dans azure/.state, mise dans Key Vault)
#             ANTHROPIC_API_KEY=sk-... bash azure/deploy.sh (met la clé dans Key Vault)
# Prérequis : az login, kubectl (az aks install-cli). Pas besoin de Docker : les images sont construites dans le cluster.
set -euo pipefail
source "$(dirname "$0")/config.sh"
etape() { echo; echo "=== $(date +%H:%M:%S) $* ==="; }
existe() { "$@" -o none 2>/dev/null; }

command -v kubectl >/dev/null || { echo "kubectl est introuvable : l'installer avec  az aks install-cli" >&2; exit 1; }

SUB_ID=$(az account show --query id -o tsv)
TENANT=$(az account show --query tenantId -o tsv)
# Identifiant (objectId) de l'utilisateur connecté, lu dans son jeton Azure plutôt que via Microsoft Graph :
# certaines règles d'accès conditionnel (réseau de l'école…) bloquent Graph sans bloquer Azure.
identifiant_utilisateur() {
  local p
  p=$(az account get-access-token --query accessToken -o tsv | cut -d. -f2 | tr '_-' '/+')
  while [ $(( ${#p} % 4 )) -ne 0 ]; do p="$p="; done
  echo "$p" | base64 -d 2>/dev/null | grep -o '"oid":"[^"]*"' | cut -d'"' -f4
}
MOI=$(identifiant_utilisateur)
[ -n "$MOI" ] || { echo "Identifiant de l'utilisateur introuvable : relancer az login" >&2; exit 1; }

etape "0. Fournisseurs de ressources de l'abonnement"
# Un abonnement neuf n'a aucun fournisseur enregistré : sans eux, la création des ressources est refusée.
for ns in Microsoft.Network Microsoft.Compute Microsoft.Storage Microsoft.ContainerRegistry \
          Microsoft.ContainerService Microsoft.DBforPostgreSQL Microsoft.KeyVault Microsoft.ManagedIdentity \
          Microsoft.OperationalInsights Microsoft.Consumption; do
  if [ "$(az provider show -n "$ns" --query registrationState -o tsv 2>/dev/null)" != "Registered" ]; then
    echo "Enregistrement de $ns"
    az provider register -n "$ns" --wait -o none
  fi
done

etape "1. Groupe de ressources $RG ($LOCATION)"
az group create -n "$RG" -l "$LOCATION" --tags $TAGS -o none

etape "2. Alerte budget ($BUDGET \$/mois)"
# Service mesuré (cours 1) : e-mail à 50, 80 et 100 % du budget. Échec non bloquant.
EMAIL=$(az account show --query user.name -o tsv)
DEBUT=$(date -u +%Y-%m-01)
az rest --method put \
  --url "https://management.azure.com/subscriptions/$SUB_ID/resourceGroups/$RG/providers/Microsoft.Consumption/budgets/budget-simplmarket?api-version=2023-05-01" \
  --body "{\"properties\":{\"category\":\"Cost\",\"amount\":$BUDGET,\"timeGrain\":\"Monthly\",
    \"timePeriod\":{\"startDate\":\"${DEBUT}T00:00:00Z\"},
    \"notifications\":{
      \"a50\":{\"enabled\":true,\"operator\":\"GreaterThan\",\"threshold\":50,\"contactEmails\":[\"$EMAIL\"]},
      \"a80\":{\"enabled\":true,\"operator\":\"GreaterThan\",\"threshold\":80,\"contactEmails\":[\"$EMAIL\"]},
      \"a100\":{\"enabled\":true,\"operator\":\"GreaterThan\",\"threshold\":100,\"contactEmails\":[\"$EMAIL\"]}}}}" \
  -o none 2>/dev/null && echo "Budget créé." || echo "Budget non créé (non bloquant) : à faire dans le portail, Cost Management."

etape "3. Réseau : VNet application ($LOCATION) + VNet données ($DB_LOCATION), peering, NSG de la base"
existe az network vnet show -g "$RG" -n "$VNET" || \
  az network vnet create -g "$RG" -n "$VNET" --address-prefixes "$VNET_CIDR" --tags $TAGS -o none
existe az network vnet subnet show -g "$RG" --vnet-name "$VNET" -n "$SNET_AKS" || \
  az network vnet subnet create -g "$RG" --vnet-name "$VNET" -n "$SNET_AKS" --address-prefixes "$SNET_AKS_CIDR" -o none
# VNet des données, dans la région de la base.
existe az network vnet show -g "$RG" -n "$VNET_DB" || \
  az network vnet create -g "$RG" -n "$VNET_DB" -l "$DB_LOCATION" --address-prefixes "$VNET_DB_CIDR" --tags $TAGS -o none
# Peering dans les deux sens : les nœuds AKS joignent la base par le réseau privé d'Azure, jamais par Internet.
existe az network vnet peering show -g "$RG" --vnet-name "$VNET" -n vers-data || \
  az network vnet peering create -g "$RG" --vnet-name "$VNET" -n vers-data \
    --remote-vnet "$(az network vnet show -g "$RG" -n "$VNET_DB" --query id -o tsv)" --allow-vnet-access -o none
existe az network vnet peering show -g "$RG" --vnet-name "$VNET_DB" -n vers-app || \
  az network vnet peering create -g "$RG" --vnet-name "$VNET_DB" -n vers-app \
    --remote-vnet "$(az network vnet show -g "$RG" -n "$VNET" --query id -o tsv)" --allow-vnet-access -o none
# Moindre privilège (cours 4) : la base n'accepte que le port 5432, et seulement depuis le sous-réseau AKS.
if ! existe az network nsg show -g "$RG" -n "$NSG_DB"; then
  az network nsg create -g "$RG" -n "$NSG_DB" -l "$DB_LOCATION" --tags $TAGS -o none
  az network nsg rule create -g "$RG" --nsg-name "$NSG_DB" -n allow-postgres-from-aks --priority 100 \
    --direction Inbound --access Allow --protocol Tcp --source-address-prefixes "$SNET_AKS_CIDR" \
    --destination-address-prefixes "$SNET_DB_CIDR" --destination-port-ranges 5432 -o none
  az network nsg rule create -g "$RG" --nsg-name "$NSG_DB" -n deny-all-inbound --priority 4000 \
    --direction Inbound --access Deny --protocol '*' --source-address-prefixes '*' \
    --destination-address-prefixes '*' --destination-port-ranges '*' -o none
fi
existe az network vnet subnet show -g "$RG" --vnet-name "$VNET_DB" -n "$SNET_DB" || \
  az network vnet subnet create -g "$RG" --vnet-name "$VNET_DB" -n "$SNET_DB" --address-prefixes "$SNET_DB_CIDR" \
    --delegations Microsoft.DBforPostgreSQL/flexibleServers --network-security-group "$NSG_DB" -o none
SNET_AKS_ID=$(az network vnet subnet show -g "$RG" --vnet-name "$VNET" -n "$SNET_AKS" --query id -o tsv)
SNET_DB_ID=$(az network vnet subnet show -g "$RG" --vnet-name "$VNET_DB" -n "$SNET_DB" --query id -o tsv)

etape "4. Registre ACR $ACR (Basic, sans compte admin)"
existe az acr show -n "$ACR" -g "$RG" || \
  az acr create -n "$ACR" -g "$RG" --sku Basic --admin-enabled false --tags $TAGS -o none
ACR_SERVER=$(az acr show -n "$ACR" --query loginServer -o tsv)

etape "5. Zone DNS privée de la base, reliée aux deux VNet"
# Les zones DNS privées sont des ressources globales, et leur lecture n'est pas toujours à jour juste après
# une écriture : une création qui répond « existe déjà » est un succès, et on réessaie les liens.
if ! existe az network private-dns zone show -g "$RG" -n "$PG_DNS_ZONE"; then
  sortie=$(az network private-dns zone create -g "$RG" -n "$PG_DNS_ZONE" --tags $TAGS -o none 2>&1) || \
    echo "$sortie" | grep -q "exists already" || { echo "$sortie" >&2; exit 1; }
fi
lier_zone() {  # $1 = nom du lien, $2 = VNet
  for _ in $(seq 1 12); do
    existe az network private-dns link vnet show -g "$RG" -z "$PG_DNS_ZONE" -n "$1" && return
    az network private-dns link vnet create -g "$RG" -z "$PG_DNS_ZONE" -n "$1" \
      --virtual-network "$2" --registration-enabled false -o none 2>/dev/null && return
    sleep 10
  done
  echo "Impossible de relier la zone DNS au VNet $2" >&2; return 1
}
lier_zone lien-vnet "$VNET"
lier_zone lien-data "$VNET_DB"
PG_DNS_ZONE_ID=$(az network private-dns zone show -g "$RG" -n "$PG_DNS_ZONE" --query id -o tsv)

# --- PostgreSQL : lancé en arrière-plan pendant la création du cluster ---
creer_postgres() {
  if ! existe az postgres flexible-server show -n "$PG" -g "$RG"; then
    # Pas d'IP publique : joignable seulement depuis les VNet. Sauvegardes automatiques 7 jours (restauration
    # à un instant donné), stockage qui grandit tout seul. Les petites tailles manquent parfois de capacité
    # (RegionalAllocationFailed) : on essaie chaque zone, puis la taille au-dessus.
    # Création par l'API Azure Resource Manager plutôt que par « az postgres flexible-server create » :
    # la CLI appelle d'abord un service global de validation DNS (getPrivateDnsZoneSuffix, en préversion)
    # qui peut être indisponible (erreur 502 InvalidGatewayHost) alors que le service régional fonctionne.
    local cree="" essai sku zone etat corps="$ICI/.pg-corps.json"
    local url="https://management.azure.com/subscriptions/$SUB_ID/resourceGroups/$RG/providers/Microsoft.DBforPostgreSQL/flexibleServers/$PG?api-version=2024-08-01"
    for essai in $PG_ESSAIS; do
      sku=${essai%%:*}; zone=${essai#*:}
      echo "PostgreSQL : essai $sku ${zone:+zone $zone}"
      ( umask 077; cat > "$corps" <<JSON
{"location":"$DB_LOCATION","sku":{"name":"$sku","tier":"Burstable"},
 "tags":{"projet":"simplmarket","owner":"$OWNER_TAG"},
 "properties":{"createMode":"Create","version":"16",
  "administratorLogin":"$PG_USER","administratorLoginPassword":"$PG_PASSWORD",
  "storage":{"storageSizeGB":32,"autoGrow":"Enabled"},
  "backup":{"backupRetentionDays":7,"geoRedundantBackup":"Disabled"},
  "highAvailability":{"mode":"Disabled"},
  "network":{"publicNetworkAccess":"Disabled","delegatedSubnetResourceId":"$SNET_DB_ID",
             "privateDnsZoneArmResourceId":"$PG_DNS_ZONE_ID"}${zone:+,
  "availabilityZone":"$zone"}}}
JSON
      )
      # Chemin au format Windows si besoin (Git Bash), la CLI Azure étant un programme Windows.
      local fichier="$corps"; command -v cygpath >/dev/null && fichier=$(cygpath -w "$corps")
      if az rest --method put --url "$url" --headers "Content-Type=application/json" --body "@$fichier" -o none; then
        # Création asynchrone (~5 min) : on attend l'état « Ready », ou l'échec.
        # Juste après la demande, le serveur peut être « introuvable » quelques secondes : une minute de marge.
        local absent=0
        for _ in $(seq 1 60); do
          etat=$(az rest --method get --url "$url" --query properties.state -o tsv 2>/dev/null || echo "Absent")
          case "$etat" in
            Ready) cree=1; break ;;
            Failed|Dropping) break ;;
            Absent) absent=$((absent + 1)); [ "$absent" -ge 4 ] && break ;;
          esac
          sleep 15
        done
      fi
      rm -f "$corps"
      [ -n "$cree" ] && { echo "PostgreSQL créé : $sku ${zone:+zone $zone}"; break; }
      echo "Refusé ou en échec (état : ${etat:-?})"
      az rest --method delete --url "$url" -o none 2>/dev/null || true
    done
    [ -n "$cree" ] || { echo "Aucune capacité PostgreSQL disponible dans $DB_LOCATION" >&2; return 1; }
  fi
  # Serveur arrêté par stop.sh ou pause.sh : on le redémarre.
  if [ "$(az postgres flexible-server show -n "$PG" -g "$RG" --query state -o tsv)" = "Stopped" ]; then
    echo "PostgreSQL arrêté : redémarrage"
    az postgres flexible-server start -n "$PG" -g "$RG" -o none
  fi
  existe az postgres flexible-server db show -s "$PG" -g "$RG" -n "$PG_DB" || \
    az postgres flexible-server db create -s "$PG" -g "$RG" -n "$PG_DB" -o none
}
PG_LOG="$ICI/postgres.log"
etape "6. PostgreSQL $PG ($DB_LOCATION) lancé en parallèle (journal : azure/postgres.log)"
creer_postgres > "$PG_LOG" 2>&1 &
PG_PID=$!

etape "7. Cluster AKS $AKS (Free, 1 à $NODE_MAX × $NODE_SIZE, disque éphémère, zones ${ZONES:-aucune})"
creer_aks() {  # $1 = type de disque système, $2 = taille en Go
  # --tier free : plan de contrôle gratuit. Autoscaler : on ne paie le 2e nœud que pendant les pics, et un nœud
  # inutile est rendu au bout de 5 min (10 par défaut). --max-pods 60 : AKS réserve de la mémoire par pod
  # possible (250 par défaut en CNI overlay) ; 60 suffit et laisse ~1 Go de plus aux applications.
  # Disque système éphémère (cache local de la VM) : gratuit et plus rapide qu'un disque managé (par défaut
  # AKS met un Premium de 128 Go, ~22 $/mois par nœud). Les nœuds n'ont aucun état à garder.
  # CNI overlay + Cilium : réseau des pods + NetworkPolicies. Pas de Container Insights (payant à l'ingestion).
  # Pas d'extension « app routing » : son nginx réserve 500m de CPU ; Traefik (k8s/45-traefik.yaml) en prend 50m.
  # shellcheck disable=SC2086
  az aks create -n "$AKS" -g "$RG" -l "$LOCATION" --tier free \
    --nodepool-name "$NODEPOOL" --node-vm-size "$NODE_SIZE" --node-count "$NODE_MIN" \
    --node-osdisk-type "$1" --node-osdisk-size "$2" --max-pods "$NODE_MAX_PODS" \
    --enable-cluster-autoscaler --min-count "$NODE_MIN" --max-count "$NODE_MAX" \
    --cluster-autoscaler-profile scale-down-unneeded-time=5m scale-down-delay-after-add=5m \
    ${ZONES:+--zones $ZONES} --vnet-subnet-id "$SNET_AKS_ID" \
    --network-plugin azure --network-plugin-mode overlay --network-dataplane cilium \
    --pod-cidr 192.168.0.0/16 --service-cidr 10.1.0.0/16 --dns-service-ip 10.1.0.10 \
    --attach-acr "$ACR" --enable-keda \
    --enable-addons azure-keyvault-secrets-provider --enable-secret-rotation \
    --auto-upgrade-channel patch --node-os-upgrade-channel NodeImage \
    --generate-ssh-keys --tags $TAGS -o none
}
if ! existe az aks show -n "$AKS" -g "$RG"; then
  if ! creer_aks Ephemeral "$NODE_OSDISK_GB"; then
    echo "Disque éphémère refusé : repli sur un disque managé de 30 Go (~5 \$/mois)"
    [ "$(az aks show -n "$AKS" -g "$RG" --query provisioningState -o tsv 2>/dev/null)" = "Failed" ] && \
      az aks delete -n "$AKS" -g "$RG" --yes -o none
    creer_aks Managed 30
  fi
fi
az aks get-credentials -n "$AKS" -g "$RG" --overwrite-existing
# L'identité du module Key Vault de l'AKS pourra lire (et seulement lire) les secrets.
KV_IDENTITY=$(az aks show -n "$AKS" -g "$RG" --query addonProfiles.azureKeyvaultSecretsProvider.identity.clientId -o tsv)
KV_IDENTITY_OID=$(az aks show -n "$AKS" -g "$RG" --query addonProfiles.azureKeyvaultSecretsProvider.identity.objectId -o tsv)

etape "8. Attente de PostgreSQL"
if ! wait "$PG_PID"; then cat "$PG_LOG"; echo "Échec de PostgreSQL" >&2; exit 1; fi
grep -v "^WARNING" "$PG_LOG" || true
PG_HOST=$(az postgres flexible-server show -n "$PG" -g "$RG" --query fullyQualifiedDomainName -o tsv)

etape "9. Key Vault $KV (secrets hors du code et hors des manifestes)"
if ! existe az keyvault show -n "$KV" -g "$RG"; then
  az keyvault create -n "$KV" -g "$RG" -l "$LOCATION" --enable-rbac-authorization true \
    --retention-days 7 --tags $TAGS -o none
fi
KV_ID=$(az keyvault show -n "$KV" -g "$RG" --query id -o tsv)
az role assignment create --assignee-object-id "$MOI" --assignee-principal-type User \
  --role "Key Vault Secrets Officer" --scope "$KV_ID" -o none 2>/dev/null || true
az role assignment create --assignee-object-id "$KV_IDENTITY_OID" --assignee-principal-type ServicePrincipal \
  --role "Key Vault Secrets User" --scope "$KV_ID" -o none 2>/dev/null || true
secret() {  # $1 = nom, $2 = valeur. Le droit RBAC peut mettre une minute à s'appliquer.
  for _ in $(seq 1 12); do
    az keyvault secret set --vault-name "$KV" -n "$1" --value "$2" -o none 2>/dev/null && return
    sleep 10
  done
  echo "Impossible d'écrire le secret $1 dans $KV" >&2; return 1
}
secret DATABASE-URL "postgresql+asyncpg://$PG_USER:$PG_PASSWORD@$PG_HOST:5432/$PG_DB?ssl=require"
# Format libpq pour le scaler PostgreSQL de KEDA.
secret KEDA-PG-CONNECTION "host=$PG_HOST port=5432 user=$PG_USER password=$PG_PASSWORD dbname=$PG_DB sslmode=require"
# La clé Gemini vit dans azure/.state (jamais commité) : destroy.sh n'y touche pas, deploy.sh la remet ici.
[ -n "${GEMINI_API_KEY:-}" ] || echo "Attention : pas de clé Gemini dans azure/.state, les agents vont échouer." >&2
secret GEMINI-API-KEY "${GEMINI_API_KEY:-a-renseigner}"
if [ -n "${ANTHROPIC_API_KEY:-}" ]; then
  secret ANTHROPIC-API-KEY "$ANTHROPIC_API_KEY"
elif ! existe az keyvault secret show --vault-name "$KV" -n ANTHROPIC-API-KEY; then
  secret ANTHROPIC-API-KEY "a-renseigner"   # Key Vault refuse une valeur vide ; inutile en mode simulé.
fi

etape "10. Images backend + frontend :$TAG"
bash "$ICI/build-images.sh"

etape "11. Manifestes Kubernetes (k8s/)"
for f in "$RACINE"/k8s/[0-9]*.yaml; do
  sed -e "s#__ACR__#$ACR_SERVER#g" -e "s#__TAG__#$TAG#g" -e "s#__KV__#$KV#g" \
      -e "s#__TENANT__#$TENANT#g" -e "s#__KV_IDENTITY__#$KV_IDENTITY#g" \
      -e "s#__DNS_LABEL__#$DNS_LABEL#g" "$f"
  echo "---"
done | kubectl apply -f -
kubectl -n traefik rollout status deploy/traefik --timeout=300s
for d in statefulset/redis deploy/api deploy/worker deploy/frontend; do
  kubectl -n simplmarket rollout status "$d" --timeout=600s
done

# Sur un cluster déjà en route, une clé ajoutée à Key Vault arrive dans le Secret Kubernetes quelques instants
# plus tard, parfois après le démarrage du worker : il ne l'aurait pas, on le redémarre.
for _ in $(seq 1 18); do
  [ -n "$(kubectl -n simplmarket get secret simplmarket-secrets -o jsonpath='{.data.GEMINI_API_KEY}')" ] && break
  sleep 10
done
if ! kubectl -n simplmarket exec deploy/worker -- printenv GEMINI_API_KEY >/dev/null 2>&1; then
  echo "Le worker a démarré avant la clé Gemini : redémarrage"
  kubectl -n simplmarket rollout restart deploy/worker
  kubectl -n simplmarket rollout status deploy/worker --timeout=300s
fi

etape "12. Vérification"
URL="http://$DNS_LABEL.$LOCATION.cloudapp.azure.com"
# On teste par l'IP publique, qui existe dès que le load balancer est prêt.
ok=""
for _ in $(seq 1 40); do
  IP=$(kubectl -n traefik get svc traefik -o jsonpath='{.status.loadBalancer.ingress[0].ip}' 2>/dev/null || true)
  if [ -n "$IP" ] && curl -fsS "http://$IP/healthz" >/dev/null 2>&1 && curl -fsS "http://$IP/api/ready" 2>/dev/null; then
    ok=1; break
  fi
  sleep 10
done
echo
kubectl get nodes -L topology.kubernetes.io/zone,node.kubernetes.io/instance-type
kubectl -n simplmarket get pods -o wide
echo
[ -n "$ok" ] || { echo "L'application ne répond pas encore sur $URL" >&2; exit 1; }
echo "Application : $URL"
echo "En fin de séance, pour ne plus rien payer : bash azure/destroy.sh"
