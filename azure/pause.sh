#!/usr/bin/env bash
# Pause longue entre deux séances : supprime le cluster AKS (VM, disques, load balancer, IP publiques :
# tout ce qui coûte à l'heure) et arrête PostgreSQL. Garde la base, les images (ACR), Key Vault et le réseau.
#   Coût en pause : ~0,30 $/jour (stockage PostgreSQL + ACR).    Reprise : bash azure/deploy.sh (~10 min, même URL).
# Attention : Azure redémarre automatiquement un PostgreSQL arrêté au bout de 7 jours. Pour une pause plus
# longue, relancer pause.sh chaque semaine, ou utiliser destroy.sh (0 $, reprise ~25 min).
set -euo pipefail
source "$(dirname "$0")/config.sh"
echo "Suppression du cluster $AKS (les données PostgreSQL et les images sont conservées)…"
az aks delete -n "$AKS" -g "$RG" --yes --no-wait
az postgres flexible-server stop -n "$PG" -g "$RG" --no-wait -o none 2>/dev/null || true
echo "Pause lancée (quelques minutes côté Azure). Reprise : bash azure/deploy.sh"
