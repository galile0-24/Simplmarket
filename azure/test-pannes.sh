#!/usr/bin/env bash
# Démo de résilience et d'élasticité, scénario par scénario (à lancer pendant la soutenance).
# Usage : bash azure/test-pannes.sh [charge|worker|worker-brutal|redis|api|noeud|etat]
# Suivre en parallèle dans un autre terminal :  kubectl -n simplmarket get pods -o wide -w
set -euo pipefail
source "$(dirname "$0")/config.sh"
NS=simplmarket
URL="http://$DNS_LABEL.$LOCATION.cloudapp.azure.com"
titre() { echo; echo "### $*"; }

etat() {
  titre "État"
  kubectl -n $NS get hpa,scaledobject 2>/dev/null || true
  kubectl -n $NS get pods -o wide
  kubectl get nodes -L topology.kubernetes.io/zone
  curl -s "$URL/api/ready"; echo
}

case "${1:-etat}" in
  charge)
    # Élasticité : 20 tâches -> KEDA voit la file grandir -> jusqu'à 6 workers -> s'ils n'ont plus de place,
    # le cluster autoscaler ajoute un 2e nœud. 2 minutes après la fin, tout redescend.
    # En mode réel, 20 tâches font environ 60 appels au modèle et atteignent les limites de l'offre gratuite :
    # passer d'abord en simulé :  kubectl -n simplmarket set env deploy/worker GENERATEUR=simule
    titre "Test de charge : 20 tâches"
    curl -s -X POST "$URL/api/jobs/lot" -H 'Content-Type: application/json' -d '{"nombre": 20}'; echo
    for _ in $(seq 1 12); do
      sleep 10
      echo "--- $(date +%T) workers : $(kubectl -n $NS get deploy worker -o jsonpath='{.status.readyReplicas}/{.spec.replicas}')  nœuds : $(kubectl get nodes --no-headers | wc -l)"
    done ;;
  worker)
    # Arrêt propre (SIGTERM) : ARQ remet la tâche en file, reprise en quelques secondes ailleurs.
    P=$(kubectl -n $NS get pod -l app=worker -o jsonpath='{.items[0].metadata.name}')
    titre "Suppression propre du worker $P"
    kubectl -n $NS delete pod "$P" --wait=false
    echo "Dans l'onglet Supervision : les tâches touchées affichent « reprise ×1 »." ;;
  worker-brutal)
    # Arrêt brutal (comme un nœud perdu) : reprise après JOB_TIMEOUT + 10 s (ConfigMap).
    P=$(kubectl -n $NS get pod -l app=worker -o jsonpath='{.items[0].metadata.name}')
    titre "Arrêt brutal du worker $P (reprise après JOB_TIMEOUT)"
    kubectl -n $NS delete pod "$P" --grace-period=0 --force ;;
  redis)
    # La file est persistée (AOF sur disque ZRS) : rien n'est perdu au redémarrage de Redis.
    titre "Redémarrage de Redis"
    kubectl -n $NS delete pod redis-0
    kubectl -n $NS rollout status statefulset/redis --timeout=180s
    kubectl -n $NS exec redis-0 -- redis-cli dbsize ;;
  api)
    # 2 réplicas derrière le Service : le site répond pendant que le pod est recréé.
    P=$(kubectl -n $NS get pod -l app=api -o jsonpath='{.items[0].metadata.name}')
    titre "Suppression de l'api $P, le site doit continuer à répondre"
    kubectl -n $NS delete pod "$P" --wait=false
    for _ in $(seq 1 10); do env -u MSYS_NO_PATHCONV curl -s -o /dev/null -w "%{http_code} " "$URL/api/agents"; sleep 1; done; echo ;;
  noeud)
    # Panne d'un nœud (simulée par un drain) : les pods partent ailleurs en respectant les PDB ;
    # s'il n'y a plus de place, le cluster autoscaler crée un nœud (éventuellement dans une autre zone).
    N=$(kubectl get nodes -o jsonpath='{.items[0].metadata.name}')
    titre "Vidage du nœud $N"
    kubectl cordon "$N"
    kubectl drain "$N" --ignore-daemonsets --delete-emptydir-data --timeout=600s || true
    echo "Remettre le nœud en service : kubectl uncordon $N" ;;
  etat) etat ;;
  *) echo "Usage : $0 [charge|worker|worker-brutal|redis|api|noeud|etat]"; exit 1 ;;
esac
