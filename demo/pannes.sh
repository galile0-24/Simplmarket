#!/usr/bin/env bash
# Démonstration des pannes et de l'élasticité, scénario par scénario, sur le cluster créé par Terraform.
#   bash demo/pannes.sh etat | charge | hpa | worker | worker-brutal | redis | api | noeud | base | maj-ratee | retablir
# Suivre en parallèle dans un autre terminal : kubectl -n simplmarket get pods -o wide -w
# Les scénarios qui créent des tâches passent le worker en simulé : aucun appel au modèle, aucun quota consommé.
set -euo pipefail
cd "$(dirname "$0")/.."
# Sous Windows, kubectl installé par az aks install-cli n’est pas toujours dans le PATH.
[ -d "$HOME/.azure-kubectl" ] && PATH="$PATH:$HOME/.azure-kubectl"

NS=simplmarket
GROUPE=${GROUPE:-rg-simplmarket}
az aks get-credentials -g "$GROUPE" -n aks-simplmarket --overwrite-existing --only-show-errors >/dev/null
kubectl version --request-timeout=20s >/dev/null 2>&1 \
  || { echo "Cluster injoignable : ajouter ton adresse à ips_admin (dépôt d'infrastructure), puis terraform apply" >&2; exit 1; }
URL=https://$(kubectl -n "$NS" get ingress simplmarket -o jsonpath="{.spec.rules[0].host}")
POSTGRES=$(az postgres flexible-server list -g "$GROUPE" --query "[0].name" -o tsv)

# Un scénario interrompu ne doit rien laisser derrière lui : un worker resté en simulé produirait de faux livrables.
retablir() {
  kubectl -n "$NS" annotate scaledobject worker autoscaling.keda.sh/paused-replicas- >/dev/null 2>&1 || true
  kubectl -n "$NS" set env deploy/worker GENERATEUR- JOB_TIMEOUT- >/dev/null 2>&1 || true
  kubectl -n "$NS" delete pod charge-api --ignore-not-found --now >/dev/null 2>&1 || true
  for n in $(kubectl get nodes -o jsonpath='{.items[*].metadata.name}' 2>/dev/null); do kubectl uncordon "$n" >/dev/null 2>&1 || true; done
  if [ -n "${BASE_ARRETEE:-}" ]; then
    az postgres flexible-server start -n "$POSTGRES" -g "$GROUPE" -o none 2>/dev/null || true
  fi
}
[ "${1:-etat}" = etat ] || trap retablir EXIT

titre() { echo; echo "### $*"; }
api() { curl -fsS -m 30 "$URL/api$1" "${@:2}"; }
code_site() { curl -s -m 5 -o /dev/null -w "%{http_code}" "$URL/api/agents" || true; }
disponibilite() {  # une requête par seconde, résumé des codes HTTP
  for _ in $(seq 1 "$1"); do code_site; echo; sleep 1; done | sort | uniq -c | tr '\n' ' '; echo
}
bilan() {  # état des tâches de test, reprises et nombre de pods qui y ont travaillé
  api "/jobs?limite=200" | python -c "
import collections, json, sys
taches = [t for t in json.load(sys.stdin) if t['origine'] == 'charge']
statuts = collections.Counter(t['statut'] for t in taches)
pods = {e['pod'] for t in taches for e in t['etapes']}
print(dict(statuts), '| reprises :', sum(t['tentatives'] > 1 for t in taches), '| pods :', len(pods))"
}
simule() { kubectl -n "$NS" set env deploy/worker GENERATEUR=simule >/dev/null; kubectl -n "$NS" rollout status deploy/worker --timeout=240s >/dev/null; }
reel() { kubectl -n "$NS" set env deploy/worker GENERATEUR- >/dev/null; kubectl -n "$NS" rollout status deploy/worker --timeout=240s >/dev/null; }
creer_taches() { api /jobs/lot -X POST -H 'Content-Type: application/json' -d "{\"nombre\": $1}" -o /dev/null; }
attendre_fin() {
  for _ in $(seq 1 60); do
    etat=$(bilan); echo "  $(date +%T) $etat"
    case "$etat" in *en_attente*|*en_cours*) sleep 10 ;; *) return 0 ;; esac
  done
  return 1
}
pod_occupe() {  # le pod qui traite une tâche : tuer un pod inactif ne prouverait rien
  local p
  for _ in $(seq 1 30); do
    p=$(api "/jobs?limite=200" | python -c "
import json, sys
for t in json.load(sys.stdin):
    if t['origine'] == 'charge' and t['statut'] == 'en_cours' and t['etapes']:
        print(t['etapes'][-1]['pod']); break")
    [ -n "$p" ] && { echo "$p"; return 0; }
    sleep 1
  done
  return 1
}
coupure_pendant() {  # durée de coupure du site tant que le processus $1 tourne, puis jusqu'au retour du site
  local coupure=0 debut limite=$(( $(date +%s) + 900 ))
  while [ "$(date +%s)" -lt "$limite" ]; do
    debut=$(date +%s)
    if [ "$(code_site)" = 200 ]; then
      kill -0 "$1" 2>/dev/null || break
    else
      coupure=$(( coupure + $(date +%s) - debut + 2 ))
    fi
    sleep 2
  done
  echo "  $(date +%T) site indisponible pendant environ $coupure s"
}

case "${1:-etat}" in
  etat)
    titre "État"
    kubectl -n "$NS" get hpa,scaledobject
    kubectl -n "$NS" get pods -o wide
    kubectl get nodes -L topology.kubernetes.io/zone
    echo "Générateur du worker : $(kubectl -n "$NS" exec deploy/worker -- printenv GENERATEUR)"
    disponibilite 3 ;;

  charge)
    # 60 tâches : KEDA voit la file grandir et monte jusqu'à 6 workers, puis redescend une fois la file vide.
    titre "Élasticité des workers : 60 tâches"
    simule; creer_taches 60
    for _ in $(seq 1 6); do sleep 10; echo "  $(date +%T) workers : $(kubectl -n "$NS" get deploy worker -o jsonpath='{.status.readyReplicas}')  $(bilan)"; done
    attendre_fin; reel
    echo "  $(date +%T) file vide, attente du retour à 1 worker"
    for _ in $(seq 1 60); do
      [ "$(kubectl -n "$NS" get deploy worker -o jsonpath='{.spec.replicas}')" -le 1 ] && { echo "  $(date +%T) retour à 1 worker"; break; }
      sleep 10
    done ;;

  hpa)
    # Charge CPU sur l'API depuis le cluster, avec l'étiquette du frontend (seul autorisé à la joindre), mais jamais
    # « prête » pour ne pas recevoir de trafic. Le HPA monte à 4 pods, puis redescend après 5 min de stabilisation.
    titre "Élasticité de l'API : charge CPU"
    kubectl -n "$NS" run charge-api --restart=Never --image=busybox:1.37 --labels=app=frontend --overrides='{"spec":{"securityContext":{"runAsNonRoot":true,"runAsUser":1000,"seccompProfile":{"type":"RuntimeDefault"}},"containers":[{"name":"charge-api","image":"busybox:1.37","command":["sh","-c","for i in 1 2 3 4 5 6 7 8; do (while :; do wget -q -O /dev/null http://api:8000/agents; done) & done; wait"],"readinessProbe":{"exec":{"command":["false"]}},"securityContext":{"allowPrivilegeEscalation":false,"capabilities":{"drop":["ALL"]}},"resources":{"requests":{"cpu":"50m"},"limits":{"cpu":"500m"}}}]}}' >/dev/null
    for _ in $(seq 1 30); do
      n=$(kubectl -n "$NS" get deploy api -o jsonpath='{.status.readyReplicas}')
      echo "  $(date +%T) api : $n pods, CPU $(kubectl -n "$NS" get hpa api -o jsonpath='{.status.currentMetrics[0].resource.current.averageUtilization}') %"
      [ "$n" -ge 4 ] && break; sleep 15
    done
    echo "  site pendant la charge : $(disponibilite 5)"
    kubectl -n "$NS" delete pod charge-api --now >/dev/null
    echo "  $(date +%T) charge retirée, retour à 2 pods attendu sous ~6 min"
    for _ in $(seq 1 40); do
      [ "$(kubectl -n "$NS" get deploy api -o jsonpath='{.spec.replicas}')" -le 2 ] && { echo "  $(date +%T) retour à 2 pods"; break; }
      sleep 15
    done ;;

  worker)
    # Arrêt propre (SIGTERM) : ARQ remet la tâche en file, un autre worker reprend à la dernière étape enregistrée.
    titre "Worker supprimé pendant le traitement"
    simule; creer_taches 20
    P=$(pod_occupe)
    echo "  $(date +%T) suppression de $P, qui traite des tâches"; kubectl -n "$NS" delete pod "$P" --wait=false >/dev/null
    attendre_fin; reel ;;

  worker-brutal)
    # Vrai crash : dépasser la limite mémoire fait envoyer SIGKILL par le noyau, sans arrêt propre.
    # ARQ ne redonne alors la tâche qu'après JOB_TIMEOUT + 10 s.
    titre "Worker tué net (reprise après 70 s avec JOB_TIMEOUT=60)"
    kubectl -n "$NS" set env deploy/worker GENERATEUR=simule JOB_TIMEOUT=60 >/dev/null
    kubectl -n "$NS" rollout status deploy/worker --timeout=240s >/dev/null
    creer_taches 10
    P=$(pod_occupe)
    echo "  $(date +%T) crash mémoire de $P, qui traite des tâches"
    kubectl -n "$NS" exec "$P" -- python -c "b'x' * 2**31" >/dev/null 2>&1 || true
    sleep 3
    echo "  arrêt constaté : $(kubectl -n "$NS" get pod "$P" -o jsonpath='{.status.containerStatuses[0].lastState.terminated.reason}')"
    attendre_fin ;;

  redis)
    # Workers en pause, tâches en attente dans Redis, redémarrage de Redis : la file survit (AOF sur disque ZRS).
    titre "Redis redémarré avec des tâches en attente"
    simule
    kubectl -n "$NS" annotate scaledobject worker autoscaling.keda.sh/paused-replicas=0 --overwrite >/dev/null
    kubectl -n "$NS" wait --for=delete pod -l app=worker --timeout=180s >/dev/null 2>&1 || true
    creer_taches 15; sleep 3
    avant=$(kubectl -n "$NS" exec redis-0 -- redis-cli dbsize | tr -d '\r')
    kubectl -n "$NS" delete pod redis-0 >/dev/null
    kubectl -n "$NS" rollout status statefulset/redis --timeout=180s >/dev/null
    echo "  clés dans Redis : $avant avant, $(kubectl -n "$NS" exec redis-0 -- redis-cli dbsize | tr -d '\r') après le redémarrage"
    kubectl -n "$NS" annotate scaledobject worker autoscaling.keda.sh/paused-replicas- >/dev/null
    attendre_fin; reel ;;

  api)
    # 2 réplicas derrière le Service : le site répond pendant que le pod est recréé.
    titre "Suppression d'une api : le site doit continuer à répondre"
    kubectl -n "$NS" delete pod "$(kubectl -n "$NS" get pod -l app=api -o jsonpath='{.items[0].metadata.name}')" --wait=false >/dev/null
    disponibilite 15 ;;

  noeud)
    # Perte de l'unique nœud, simulée par un vidage : l'autoscaler crée un nœud, les pods y partent en respectant
    # les PDB. Traefik (1 réplica) attend ce nœud : la coupure mesurée est le prix d'un seul nœud hors pics.
    titre "Vidage d'un nœud"
    N=$(kubectl -n "$NS" get pod -l app.kubernetes.io/name=traefik -o jsonpath='{.items[0].spec.nodeName}')
    kubectl cordon "$N" >/dev/null
    kubectl drain "$N" --ignore-daemonsets --delete-emptydir-data --timeout=600s >/dev/null 2>&1 &
    VIDAGE=$!
    echo "  $(date +%T) vidage de $N lancé"
    coupure_pendant "$VIDAGE"
    wait "$VIDAGE" || echo "  le vidage n'a pas fini dans le délai"
    disponibilite 10
    kubectl get nodes ;;

  base)
    # Base injoignable : l'api sort de l'équilibrage (erreur 504 rapide) sans être tuée, puis revient seule.
    titre "PostgreSQL arrêté puis relancé (~10 min)"
    BASE_ARRETEE=1
    az postgres flexible-server stop -n "$POSTGRES" -g "$GROUPE" -o none
    sleep 30; kubectl -n "$NS" get pods -l app=api; disponibilite 5
    az postgres flexible-server start -n "$POSTGRES" -g "$GROUPE" -o none
    BASE_ARRETEE=""
    sleep 60; kubectl -n "$NS" get pods -l app=api; disponibilite 5 ;;

  maj-ratee)
    # Une version qui ne démarre pas : les anciens pods continuent de servir, puis retour arrière.
    titre "Mise à jour défectueuse puis retour arrière"
    image=$(kubectl -n "$NS" get deploy api -o jsonpath='{.spec.template.spec.containers[0].image}')
    kubectl -n "$NS" set image deploy/api "api=${image%:*}:version-inexistante" >/dev/null
    sleep 30; kubectl -n "$NS" get pods -l app=api; disponibilite 5
    kubectl -n "$NS" rollout undo deploy/api >/dev/null
    kubectl -n "$NS" rollout status deploy/api --timeout=240s
    disponibilite 3 ;;

  retablir)
    # Remet le cluster en état normal après une interruption (réseau coupé, PC en veille) : fait à la sortie.
    titre "Retour à l'état normal"
    BASE_ARRETEE=1 ;;

  *) sed -n 3p "$0"; exit 1 ;;
esac
