#!/usr/bin/env bash
# Déploie (ou met à jour) l'application dans AKS : Traefik, frontend, api, workers, Redis.
#   SUFFIXE=<suffixe de l'environnement> bash deploiement/deployer.sh <version>
# <version> : tag des images déjà poussées dans le registre (le commit Git, dans le pipeline).
# Il faut être connecté à Azure (az login) avec le rôle Contributor sur le groupe de l'environnement.
#
# Le chart est installé par « az aks command invoke » : la commande passe par Azure Resource Manager et
# s'exécute dans le cluster. L'API Kubernetes peut ainsi rester fermée aux adresses inconnues (runners GitHub).
set -euo pipefail

VERSION=${1:?Usage : SUFFIXE=... bash deploiement/deployer.sh <version des images>}
SUFFIXE=${SUFFIXE:?SUFFIXE manquant : valeur de suffixe dans prod.tfvars, dépôt d’infrastructure}
PROJET=${PROJET:-simplmarket}
REGION=${REGION:-belgiumcentral}
GROUPE="rg-$PROJET"
cd "$(dirname "$0")/.."

# Valeurs lues dans Azure, sous les noms que leur donne le dépôt d'infrastructure. Aucune n'est secrète.
REGISTRE=$(az acr show -n "acr$PROJET$SUFFIXE" --query loginServer -o tsv)
CLIENT_ID=$(az identity show -g "$GROUPE" -n "id-$PROJET-app" --query clientId -o tsv)
TENANT_ID=$(az account show --query tenantId -o tsv)
STOCKAGE=$(az storage account show -g "$GROUPE" -n "st$PROJET$SUFFIXE" --query primaryEndpoints.blob -o tsv)
TELEMETRIE=$(az resource show -g "$GROUPE" -n "appi-$PROJET" --resource-type microsoft.insights/components \
  --query properties.ConnectionString -o tsv)

travail=$(mktemp -d)
trap 'cd / && rm -rf "$travail" 2>/dev/null || true' EXIT
cp -r k8s deploiement/namespace.yaml "$travail/"
cat > "$travail/valeurs.yaml" <<EOF
registre: $REGISTRE
version: "$VERSION"
domaine: $PROJET-$SUFFIXE.$REGION.cloudapp.azure.com
azure:
  tenantId: $TENANT_ID
  clientId: $CLIENT_ID
  keyVault: kv-$PROJET-$SUFFIXE
config:
  STOCKAGE_URL: $STOCKAGE
  APPLICATIONINSIGHTS_CONNECTION_STRING: "$TELEMETRIE"
traefik:
  service:
    annotations:
      service.beta.kubernetes.io/azure-dns-label-name: $PROJET-$SUFFIXE
EOF

cd "$travail"
# --wait : le déploiement n'est réussi que si les nouveaux pods sont prêts ; sinon Kubernetes garde les anciens.
sortie=$(az aks command invoke -g "$GROUPE" -n "aks-$PROJET" --file . --command "
  kubectl apply -f namespace.yaml &&
  helm dependency update k8s > /dev/null &&
  helm upgrade --install simplmarket k8s -n simplmarket -f valeurs.yaml --skip-crds --wait --timeout 10m" 2>&1)
echo "$sortie"
grep -q "exitcode=0" <<< "$sortie"
