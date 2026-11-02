#!/usr/bin/env bash
# Construit et pousse les images backend et frontend (version $TAG) dans l'ACR.
# Ordre de préférence :
#   1. ACR Tasks (build dans Azure)      -> refusé sur Azure for Students (TasksOperationsNotAllowed)
#   2. Docker en local                   -> si Docker tourne
#   3. Kaniko dans le cluster AKS        -> aucun Docker nécessaire : le code part dans un pod qui construit
#                                           l'image et la pousse dans l'ACR
# Une version déjà présente dans l'ACR n'est pas reconstruite, sauf si le code contient des modifications
# non commitées (version en « -dirty »).
set -euo pipefail
source "$(dirname "$0")/config.sh"
ACR=$(sortie acr)
ACR_SERVEUR=$(sortie acr_serveur)
KANIKO_IMAGE=gcr.io/kaniko-project/executor:v1.23.2

deja_publiee() {
  case "$TAG" in *-dirty) return 1 ;; esac
  az acr repository show -n "$ACR" --image "$1:$TAG" -o none 2>/dev/null
}

avec_acr_tasks() { az acr build -r "$ACR" -t "$1:$TAG" "$2" --no-logs -o none 2>/dev/null; }

avec_docker() {
  docker info >/dev/null 2>&1 || return 1
  az acr login -n "$ACR" >/dev/null
  docker build -t "$ACR_SERVEUR/$1:$TAG" "$2" && docker push "$ACR_SERVEUR/$1:$TAG"
}

avec_kaniko() {  # $1 = image, $2 = dossier
  kubectl get ns build >/dev/null 2>&1 || kubectl create ns build >/dev/null
  # Jeton ACR temporaire (3 h), retiré du cluster dès la fin de la construction, même en cas d'échec.
  trap 'kubectl -n build delete secret acr-push --ignore-not-found >/dev/null 2>&1 || true' RETURN
  local jeton auth
  jeton=$(az acr login -n "$ACR" --expose-token --query accessToken -o tsv 2>/dev/null)
  auth=$(printf '00000000-0000-0000-0000-000000000000:%s' "$jeton" | base64 | tr -d '\n')
  kubectl -n build create secret generic acr-push \
    --from-literal=config.json="{\"auths\":{\"$ACR_SERVEUR\":{\"auth\":\"$auth\"}}}" \
    --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  local pod="kaniko-$1-$(date +%s)"
  # Le code source est envoyé sur l'entrée standard du pod (tar.gz), Kaniko construit puis pousse.
  tar -czf - -C "$2" --exclude=node_modules --exclude=dist --exclude=.venv --exclude=__pycache__ --exclude=tests . |
    kubectl -n build run "$pod" --rm -i --quiet --restart=Never --image="$KANIKO_IMAGE" \
      --overrides="{\"spec\":{\"containers\":[{
        \"name\":\"$pod\",\"image\":\"$KANIKO_IMAGE\",\"stdin\":true,\"stdinOnce\":true,
        \"args\":[\"--context=tar://stdin\",\"--destination=$ACR_SERVEUR/$1:$TAG\",\"--snapshot-mode=redo\",\"--use-new-run\"],
        \"resources\":{\"requests\":{\"cpu\":\"250m\",\"memory\":\"768Mi\"},\"limits\":{\"cpu\":\"1500m\",\"memory\":\"2Gi\"}},
        \"volumeMounts\":[{\"name\":\"docker-config\",\"mountPath\":\"/kaniko/.docker\"}]}],
        \"volumes\":[{\"name\":\"docker-config\",\"secret\":{\"secretName\":\"acr-push\"}}]}}"
}

construire() {  # $1 = image, $2 = dossier
  if deja_publiee "$1"; then echo "$1:$TAG déjà dans l'ACR"; return; fi
  echo "--- $1:$TAG"
  if avec_acr_tasks "$1" "$2"; then echo "construite par ACR Tasks"; return; fi
  if avec_docker "$1" "$2"; then echo "construite par Docker (local)"; return; fi
  echo "ACR Tasks refusé et Docker indisponible : construction par Kaniko dans le cluster"
  avec_kaniko "$1" "$2"
  az acr repository show -n "$ACR" --image "$1:$TAG" -o none 2>/dev/null \
    || { echo "Échec de la construction de $1:$TAG" >&2; return 1; }
}

construire simplmarket-backend backend
construire simplmarket-frontend frontend
