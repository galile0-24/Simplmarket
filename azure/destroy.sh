#!/usr/bin/env bash
# Supprime toute l'application : cluster, base, registre, coffre, réseau. Irréversible : données PostgreSQL perdues.
# Le Blob du state reste en place (quelques centimes par mois) : bash azure/deploy.sh recrée tout, avec la même URL.
# Pour supprimer aussi le state : bash azure/destroy.sh --avec-state
set -euo pipefail
source "$(dirname "$0")/config.sh"
SUFFIXE=$(sed -n 's/^suffixe *= *"\(.*\)"/\1/p' "$TFVARS")
ARM_SUBSCRIPTION_ID=$(az account show --query id -o tsv)
TF_VAR_email_alerte=$(az account show --query user.name -o tsv)
export ARM_SUBSCRIPTION_ID TF_VAR_email_alerte

read -r -p "Supprimer définitivement l'application et ses données ? (oui/non) " r
[ "$r" = "oui" ] || exit 1
tf destroy -input=false -auto-approve

if [ "${1:-}" = "--avec-state" ]; then
  terraform -chdir=infrastructure/bootstrap destroy -input=false -auto-approve -var "suffixe=$SUFFIXE"
fi
echo "Tout est supprimé."
