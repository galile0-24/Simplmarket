#!/usr/bin/env bash
# Coupe le calcul payant quand on ne travaille pas : plus de facturation des VM ni du serveur PostgreSQL
# (restent facturés : disques, stockage PostgreSQL, ACR, quelques centimes par jour).
# Attention : Azure redémarre automatiquement un PostgreSQL arrêté au bout de 7 jours.
set -euo pipefail
source "$(dirname "$0")/config.sh"
az aks stop -n "$AKS" -g "$RG" --no-wait
az postgres flexible-server stop -n "$PG" -g "$RG" --no-wait
echo "Arrêt demandé (AKS + PostgreSQL). Relancer : bash azure/start.sh"
