# Paramètres communs aux scripts azure/*.sh.
# Les noms d'ACR, de Key Vault et de serveur PostgreSQL doivent être uniques dans tout Azure :
# un suffixe est tiré une fois puis gardé dans azure/.state (non commité, contient aussi le mot de passe PostgreSQL).

# Git Bash (Windows) réécrit les arguments commençant par « / » en chemins Windows, ce qui casse
# les identifiants Azure (/subscriptions/...). On désactive cette conversion.
export MSYS_NO_PATHCONV=1
# kubectl installé par « az aks install-cli » : pas toujours dans le PATH de Git Bash.
[ -d "$HOME/.azure-kubectl" ] && export PATH="$PATH:$HOME/.azure-kubectl"

# Azure for Students : 5 régions autorisées (francecentral, switzerlandnorth, belgiumcentral, italynorth, austriaeast).
# belgiumcentral : la seule où l'abonnement autorise une petite VM avec du quota (D2as_v4), avec 3 zones de
# disponibilité, et voisine de la France. En francecentral, seules des VM v7 sont permises, avec un quota de 0.
LOCATION=${LOCATION:-belgiumcentral}
RG=${RG:-rg-simplmarket}
OWNER_TAG=${OWNER_TAG:-mehdi}
TAG=${TAG:-v4}                              # version des images : à augmenter à chaque changement de code (jamais « latest »)

# Base de données dans une autre région : belgiumcentral n'a plus de capacité PostgreSQL Burstable
# (RegionalAllocationFailed sur B1ms et B2s, dans les 3 zones). francecentral en a, et elle est voisine.
DB_LOCATION=${DB_LOCATION:-francecentral}

# Réseau (cours 4) : un VNet par région, reliés par un peering privé (le trafic ne passe jamais par Internet).
VNET=vnet-simplmarket                              # belgiumcentral : application
VNET_CIDR=10.0.0.0/16
SNET_AKS=snet-aks ;  SNET_AKS_CIDR=10.0.0.0/22     # nœuds AKS (les pods ont leurs propres IP : CNI overlay)
VNET_DB=vnet-simplmarket-data                      # francecentral : données
VNET_DB_CIDR=10.2.0.0/16                           # ne chevauche ni 10.0/16, ni les Services AKS (10.1/16)
SNET_DB=snet-db   ;  SNET_DB_CIDR=10.2.0.0/24      # PostgreSQL, sans IP publique
NSG_DB=nsg-snet-db

# Calcul (cours 3) : la série B « burstable » serait la moins chère, mais Azure for Students ne l'autorise
# pas dans ces régions. D2as_v4 (2 vCPU AMD, 8 Go, usage général) est la moins chère des tailles permises.
# Quota de la famille DASv4 : 4 vCPU => 2 nœuds au maximum.
AKS=aks-simplmarket
NODEPOOL=sys
NODE_SIZE=${NODE_SIZE:-Standard_D2as_v4}
# Disque système éphémère : il doit tenir dans le cache de la VM (50 Go pour D2as_v4).
NODE_OSDISK_GB=${NODE_OSDISK_GB:-48}
# Pods max par nœud : AKS réserve de la mémoire en proportion (250 par défaut en CNI overlay).
NODE_MAX_PODS=${NODE_MAX_PODS:-60}
NODE_MIN=${NODE_MIN:-1}
NODE_MAX=${NODE_MAX:-2}
# Zones de disponibilité : le 2e nœud ajouté par l'autoscaler peut être dans un autre datacenter.
# Mettre ZONES="" dans une région qui n'en propose pas.
ZONES=${ZONES-1 2 3}

# Budget mensuel (alerte e-mail à 50 %, 80 % et 100 %) : bas exprès, pour être prévenu très tôt.
BUDGET=${BUDGET:-10}

ICI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RACINE="$(cd "$ICI/.." && pwd)"
STATE="$ICI/.state"
if [ ! -f "$STATE" ]; then
  umask 077
  {
    echo "SUFFIXE=$(tr -dc 'a-z0-9' </dev/urandom | head -c 6)"
    # Majuscule + minuscule + chiffre, sans caractère à échapper dans une URL.
    echo "PG_PASSWORD=Sm$(tr -dc 'a-zA-Z0-9' </dev/urandom | head -c 28)9"
  } > "$STATE"
fi
cle_gemini=${GEMINI_API_KEY:-}
# shellcheck disable=SC1090
source "$STATE"
# Une clé donnée en variable d'environnement remplace celle de .state, et y est gardée.
if [ -n "$cle_gemini" ] && [ "$cle_gemini" != "${GEMINI_API_KEY:-}" ]; then
  sed -i '/^GEMINI_API_KEY=/d' "$STATE"
  echo "GEMINI_API_KEY=$cle_gemini" >> "$STATE"
  GEMINI_API_KEY=$cle_gemini
fi

ACR=acrsimplmarket$SUFFIXE
KV=kv-simplmarket-$SUFFIXE
PG=pg-simplmarket-fr-$SUFFIXE                # région dans le nom : la base est en $DB_LOCATION
PG_USER=agence
PG_DB=agence
# Tailles PostgreSQL essayées dans l'ordre (« taille:zone », zone vide = au choix d'Azure).
# B1ms (1 vCPU, 2 Go) suffit ; B2s (2 vCPU, 4 Go) seulement si B1ms manque de capacité.
PG_ESSAIS=${PG_ESSAIS:-"Standard_B1ms: Standard_B1ms:1 Standard_B1ms:2 Standard_B1ms:3 Standard_B2s: Standard_B2s:1 Standard_B2s:2 Standard_B2s:3"}
# Zone DNS privée de la base (Azure refuse un nom qui reprend celui du serveur).
PG_DNS_ZONE=agence-db.postgres.database.azure.com
DNS_LABEL=simplmarket-$SUFFIXE              # => http://simplmarket-xxxxxx.belgiumcentral.cloudapp.azure.com
TAGS="projet=simplmarket owner=$OWNER_TAG"
