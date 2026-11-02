# Paramètres communs aux scripts azure/*.sh.
# L'infrastructure est décrite par Terraform (infrastructure/) : les noms des ressources viennent de ses sorties.

# Git Bash (Windows) réécrit les arguments commençant par « / » en chemins Windows, ce qui casse
# les identifiants Azure (/subscriptions/...). On désactive cette conversion.
export MSYS_NO_PATHCONV=1
# kubectl et terraform installés dans ce dossier ne sont pas toujours dans le PATH de Git Bash.
[ -d "$HOME/.azure-kubectl" ] && export PATH="$PATH:$HOME/.azure-kubectl"

ICI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RACINE="$(cd "$ICI/.." && pwd)"
# terraform.exe ne comprend pas les chemins Git Bash (/c/...) : on travaille en chemins relatifs.
cd "$RACINE"

NS=simplmarket
TFVARS=infrastructure/terraform.tfvars
# Version des images : le commit Git (cours 5 : savoir exactement ce qui tourne en production).
TAG=${TAG:-$(git describe --tags --always --dirty 2>/dev/null || echo dev)}

tf() { terraform -chdir=infrastructure "$@"; }
sortie() { tf output -raw "$1"; }

# Abonnement, e-mail et adresse IP : lus à l'exécution, jamais écrits dans le code.
variables_azure() {
  ARM_SUBSCRIPTION_ID=$(az account show --query id -o tsv)
  TF_VAR_email_alerte=$(az account show --query user.name -o tsv)
  # Moindre privilège : l'API Kubernetes n'accepte que l'adresse de la personne qui déploie.
  # Pour ajouter un coéquipier : TF_VAR_ips_api_autorisees='["adresse1/32","adresse2/32"]' bash azure/deploy.sh
  TF_VAR_ips_api_autorisees=${TF_VAR_ips_api_autorisees:-"[\"$(curl -fsS -m 15 https://api.ipify.org)/32\"]"}
  export ARM_SUBSCRIPTION_ID TF_VAR_email_alerte TF_VAR_ips_api_autorisees
}
