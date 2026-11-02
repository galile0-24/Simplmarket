#!/usr/bin/env bash
# Coupure courte : plus de facturation des VM ni du serveur PostgreSQL, environ 1 $ par jour
# (restent le load balancer, les IP, le stockage et le registre). Pour une coupure longue : destroy.sh.
# Attention : Azure redémarre automatiquement un PostgreSQL arrêté au bout de 7 jours.
set -euo pipefail
source "$(dirname "$0")/config.sh"
az aks stop -n "$(sortie aks)" -g "$(sortie groupe)" --no-wait
az postgres flexible-server stop -n "$(sortie postgres)" -g "$(sortie groupe)" --no-wait
echo "Arrêt demandé (AKS et PostgreSQL). Relancer : bash azure/start.sh"
