#!/usr/bin/env bash
# Redémarre l'environnement arrêté par stop.sh (~7 min). La base d'abord : l'api l'attend au démarrage.
set -euo pipefail
source "$(dirname "$0")/config.sh"
az postgres flexible-server start -n "$(sortie postgres)" -g "$(sortie groupe)" -o none
az aks start -n "$(sortie aks)" -g "$(sortie groupe)" -o none
az aks get-credentials -n "$(sortie aks)" -g "$(sortie groupe)" --overwrite-existing
kubectl -n "$NS" rollout status deploy/api --timeout=600s
kubectl -n "$NS" get pods -o wide
# L'adresse n'est annoncée que si le site répond vraiment, certificat compris.
URL=$(sortie url_site)
for _ in $(seq 1 30); do
  curl -fsS --ssl-no-revoke -m 10 "$URL/healthz" >/dev/null 2>&1 && break
  sleep 10
done
curl -fsS --ssl-no-revoke -m 10 "$URL/healthz" >/dev/null || { echo "Le site ne répond pas en HTTPS sur $URL" >&2; exit 1; }
echo "Application : $URL"
