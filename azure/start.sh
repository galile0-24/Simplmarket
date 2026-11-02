#!/usr/bin/env bash
# Redémarre l'environnement arrêté par stop.sh (~5 min). La base d'abord : l'api l'attend au démarrage.
set -euo pipefail
source "$(dirname "$0")/config.sh"
az postgres flexible-server start -n "$(sortie postgres)" -g "$(sortie groupe)" -o none
az aks start -n "$(sortie aks)" -g "$(sortie groupe)" -o none
az aks get-credentials -n "$(sortie aks)" -g "$(sortie groupe)" --overwrite-existing
kubectl -n "$NS" rollout status deploy/api --timeout=600s
kubectl -n "$NS" get pods -o wide
echo "Application : $(sortie url_site)"
