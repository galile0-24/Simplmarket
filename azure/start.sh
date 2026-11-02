#!/usr/bin/env bash
# Redémarre l'environnement arrêté par stop.sh (compter ~5 min). La base d'abord : l'api l'attend au démarrage.
set -euo pipefail
source "$(dirname "$0")/config.sh"
az postgres flexible-server start -n "$PG" -g "$RG" -o none
az aks start -n "$AKS" -g "$RG" -o none
az aks get-credentials -n "$AKS" -g "$RG" --overwrite-existing
kubectl -n simplmarket rollout status deploy/api --timeout=600s
kubectl -n simplmarket get pods -o wide
echo "Application : http://$DNS_LABEL.$LOCATION.cloudapp.azure.com"
