#!/usr/bin/env bash
# Supprime TOUT (groupe de ressources, et le groupe MC_* créé par AKS). Irréversible : données PostgreSQL perdues.
# Coût ensuite : 0 $. Pour tout recréer à l'identique (même URL) : bash azure/deploy.sh (~25 min).
set -euo pipefail
source "$(dirname "$0")/config.sh"
read -r -p "Supprimer définitivement $RG et tout son contenu ? (oui/non) " r
[ "$r" = "oui" ] || exit 1
echo "Suppression de $RG (5 à 10 min)…"
az group delete -n "$RG" --yes
# Azure garde un Key Vault supprimé 7 jours sous son nom : on le purge pour que deploy.sh puisse le recréer.
az keyvault purge -n "$KV" --location "$LOCATION" -o none 2>/dev/null || true
echo "Tout est supprimé. azure/.state est conservé : deploy.sh recréera les mêmes noms et la même URL."
