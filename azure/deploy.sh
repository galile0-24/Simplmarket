#!/usr/bin/env bash
# Déploie Simplmarket : Terraform crée l'infrastructure, puis les images et les manifestes Kubernetes suivent.
# Relançable : Terraform ne change que ce qui diffère, et une image déjà publiée n'est pas reconstruite.
#
# Mode d'emploi économique (environnement éphémère) :
#   début de séance : bash azure/deploy.sh    (~15 min)
#   fin de séance   : bash azure/destroy.sh   (quelques centimes par mois ensuite : le state)
#
# Prérequis : az login, terraform, kubectl, et infrastructure/terraform.tfvars (voir l'exemple).
# Pas besoin de Docker : les images sont construites dans le cluster.
set -euo pipefail
source "$(dirname "$0")/config.sh"
etape() { echo; echo "=== $(date +%H:%M:%S) $* ==="; }

for outil in az kubectl terraform; do
  command -v "$outil" >/dev/null || { echo "$outil est introuvable" >&2; exit 1; }
done
[ -f "$TFVARS" ] || { echo "Copier $TFVARS.example en $TFVARS, puis le compléter." >&2; exit 1; }
SUFFIXE=$(sed -n 's/^suffixe *= *"\(.*\)"/\1/p' "$TFVARS")

# Abonnement, e-mail et adresse IP : lus à l'exécution, jamais écrits dans le code.
ARM_SUBSCRIPTION_ID=$(az account show --query id -o tsv)
TF_VAR_email_alerte=$(az account show --query user.name -o tsv)
# Moindre privilège : l'API Kubernetes n'accepte que l'adresse de la personne qui déploie.
# Pour ajouter un coéquipier : TF_VAR_ips_api_autorisees='["adresse1/32","adresse2/32"]' bash azure/deploy.sh
TF_VAR_ips_api_autorisees=${TF_VAR_ips_api_autorisees:-"[\"$(curl -fsS -m 15 https://api.ipify.org)/32\"]"}
export ARM_SUBSCRIPTION_ID TF_VAR_email_alerte TF_VAR_ips_api_autorisees

etape "1. Blob privé qui garde le state Terraform"
terraform -chdir=infrastructure/bootstrap init -input=false >/dev/null
terraform -chdir=infrastructure/bootstrap apply -input=false -auto-approve -var "suffixe=$SUFFIXE"
terraform -chdir=infrastructure/bootstrap output -raw backend_hcl > infrastructure/backend.hcl

etape "2. Infrastructure : terraform plan puis apply"
# Le droit sur le Blob, tout juste donné, met quelques minutes à s'appliquer lors du tout premier déploiement.
for essai in $(seq 1 30); do
  tf init -input=false -reconfigure -backend-config=backend.hcl >/dev/null 2>&1 && break
  [ "$essai" -lt 30 ] || { tf init -input=false -reconfigure -backend-config=backend.hcl; exit 1; }
  echo "Accès au state pas encore actif, nouvel essai dans 20 s"
  sleep 20
done
tf plan -input=false -out=tfplan
tf apply -input=false tfplan
rm -f infrastructure/tfplan

az aks get-credentials -n "$(sortie aks)" -g "$(sortie groupe)" --overwrite-existing

etape "3. Images backend et frontend, version $TAG"
TAG=$TAG bash "$ICI/build-images.sh"

etape "4. Manifestes Kubernetes (k8s/)"
ACR_SERVEUR=$(sortie acr_serveur)
for f in k8s/[0-9]*.yaml; do
  sed -e "s#__ACR__#$ACR_SERVEUR#g" -e "s#__TAG__#$TAG#g" -e "s#__KV__#$(sortie key_vault)#g" \
      -e "s#__TENANT__#$(sortie tenant_id)#g" -e "s#__KV_IDENTITY__#$(sortie identite_key_vault_client_id)#g" \
      -e "s#__DNS_LABEL__#$(sortie dns_label)#g" -e "s#__FQDN__#$(sortie fqdn)#g" "$f"
  echo "---"
done | kubectl apply -f -
kubectl -n traefik rollout status deploy/traefik --timeout=300s
for d in statefulset/redis deploy/api deploy/worker deploy/frontend; do
  kubectl -n "$NS" rollout status "$d" --timeout=600s
done

# Sur un cluster déjà en route, une clé ajoutée à Key Vault arrive dans le Secret Kubernetes quelques instants
# plus tard, parfois après le démarrage du worker : il ne l'aurait pas, on le redémarre.
for _ in $(seq 1 18); do
  [ -n "$(kubectl -n "$NS" get secret simplmarket-secrets -o jsonpath='{.data.GEMINI_API_KEY}')" ] && break
  sleep 10
done
if ! kubectl -n "$NS" exec deploy/worker -- printenv GEMINI_API_KEY >/dev/null 2>&1; then
  echo "Le worker a démarré avant la clé Gemini : redémarrage"
  kubectl -n "$NS" rollout restart deploy/worker
  kubectl -n "$NS" rollout status deploy/worker --timeout=300s
fi

etape "5. Vérification : HTTPS avec un vrai certificat (Let's Encrypt)"
URL=$(sortie url_site)
ok=""
for _ in $(seq 1 40); do
  # --ssl-no-revoke : Let's Encrypt ne publie plus de liste que le curl de Windows sache vérifier.
  if curl -fsS --ssl-no-revoke -m 10 "$URL/healthz" >/dev/null 2>&1; then ok=1; break; fi
  sleep 10
done
kubectl get nodes -L topology.kubernetes.io/zone,node.kubernetes.io/instance-type
kubectl -n "$NS" get pods -o wide
echo
[ -n "$ok" ] || { echo "Le site ne répond pas en HTTPS sur $URL" >&2; exit 1; }
echo "Application : $URL"
echo "Identifiant : $(sortie identifiant_site)"
echo "Mot de passe : terraform -chdir=infrastructure output -raw mot_de_passe_site"
echo "En fin de séance, pour ne plus payer : bash azure/destroy.sh"
