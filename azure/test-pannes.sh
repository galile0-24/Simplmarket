#!/usr/bin/env bash
# Démo de résilience et d'élasticité, scénario par scénario, utilisable en soutenance.
#   bash azure/test-pannes.sh etat | charge | hpa | ajout-noeud | worker | worker-brutal | redis | api | noeud | base | sauvegarde | maj-ratee | retablir
# Suivre en parallèle dans un autre terminal : kubectl -n simplmarket get pods -o wide -w
# Les scénarios qui créent des tâches passent le worker en simulé : aucun appel au modèle, aucun quota consommé.
set -euo pipefail
source "$(dirname "$0")/config.sh"
# Ici, aucun identifiant Azure à protéger, et curl a besoin que /dev/null soit converti sous Git Bash.
unset MSYS_NO_PATHCONV

# L'API Kubernetes n'accepte qu'une adresse IP : après un changement de réseau, deploy.sh met l'autorisation à jour.
kubectl version --request-timeout=20s >/dev/null 2>&1 || { echo "Cluster injoignable : si le réseau a changé, relancer azure/deploy.sh" >&2; exit 1; }

# Un scénario interrompu ne doit rien laisser derrière lui : un worker resté en simulé produirait de faux livrables.
retablir() {
  kubectl -n "$NS" annotate scaledobject worker autoscaling.keda.sh/paused-replicas- >/dev/null 2>&1 || true
  kubectl -n "$NS" set env deploy/worker GENERATEUR- JOB_TIMEOUT- >/dev/null 2>&1 || true
  kubectl -n default delete deployment reservation --ignore-not-found >/dev/null 2>&1 || true
  kubectl -n "$NS" delete pod charge-api --ignore-not-found --now >/dev/null 2>&1 || true
  if [ -n "${COPIE_BASE:-}" ]; then
    MSYS_NO_PATHCONV=1 az postgres flexible-server delete -y -n "$COPIE_BASE" -g "$(sortie groupe)" -o none 2>/dev/null || true
  fi
  for n in $(kubectl get nodes -o jsonpath='{.items[*].metadata.name}' 2>/dev/null); do kubectl uncordon "$n" >/dev/null 2>&1 || true; done
  if [ -n "${BASE_ARRETEE:-}" ]; then
    MSYS_NO_PATHCONV=1 az postgres flexible-server start -n "$(sortie postgres)" -g "$(sortie groupe)" -o none 2>/dev/null || true
  fi
}
[ "${1:-etat}" = etat ] || trap retablir EXIT

URL=$(sortie url_site)
AUTH="$(sortie identifiant_site):$(sortie mot_de_passe_site)"
titre() { echo; echo "### $*"; }
api() { curl -fsS --ssl-no-revoke -m 30 -u "$AUTH" "$URL/api$1" "${@:2}"; }

bilan() {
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
attendre_fin() {  # attend que toutes les tâches de charge soient terminées
  for _ in $(seq 1 "${1:-60}"); do
    sortie_bilan=$(bilan); echo "  $(date +%T) $sortie_bilan"
    case "$sortie_bilan" in *en_attente*|*en_cours*) sleep 10 ;; *) return 0 ;; esac
  done
  return 1
}
code_site() { curl -s --ssl-no-revoke -m 5 -o /dev/null -w "%{http_code}" -u "$AUTH" "$URL/api/agents" || true; }
disponibilite() {  # une requête par seconde, résumé des codes HTTP
  for _ in $(seq 1 "$1"); do code_site; echo; sleep 1; done | sort | uniq -c | tr '\n' ' '; echo
}
coupure_pendant() {  # mesure la coupure du site tant que le processus $1 tourne, puis jusqu'au retour du site (15 min au plus)
  local coupure=0 debut limite=$(( $(date +%s) + 900 ))
  while [ "$(date +%s)" -lt "$limite" ]; do
    debut=$(date +%s)
    if [ "$(code_site)" = 200 ]; then
      kill -0 "$1" 2>/dev/null || break
      sleep 2
    else
      sleep 2
      coupure=$(( coupure + $(date +%s) - debut ))
    fi
  done
  echo "  $(date +%T) site indisponible pendant environ $coupure s au total"
}
pod_occupe() {  # attend qu'une tâche ait commencé, et donne le pod qui la traite : tuer un pod inactif ne prouverait rien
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
nombre_noeuds() { kubectl get nodes --no-headers | wc -l; }
attendre_un_noeud() {  # un scénario précédent peut avoir laissé un 2e nœud : on part de 1 pour que la mesure ait un sens
  for _ in $(seq 1 45); do [ "$(nombre_noeuds)" -le 1 ] && break; sleep 20; done
  [ "$(nombre_noeuds)" -le 1 ] || { echo "  toujours $(nombre_noeuds) nœuds après 15 min : mesure annulée" >&2; return 1; }
  echo "  $(date +%T) départ : 1 nœud"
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
    titre "Élasticité : 60 tâches"
    simule; creer_taches 60
    for _ in $(seq 1 6); do sleep 10; echo "  $(date +%T) workers : $(kubectl -n "$NS" get deploy worker -o jsonpath='{.status.readyReplicas}')  $(bilan)"; done
    attendre_fin; reel
    echo "  $(date +%T) file vide, attente du retour à 1 worker"
    for _ in $(seq 1 60); do
      n=$(kubectl -n "$NS" get deploy worker -o jsonpath='{.spec.replicas}')
      [ "$n" -le 1 ] && { echo "  $(date +%T) retour à 1 worker"; break; }; sleep 10
    done ;;

  hpa)
    # Charge CPU sur l'API depuis le cluster, avec l'étiquette du frontend, seul autorisé à la joindre (jamais « prêt », pour
    # ne pas recevoir de trafic). Le HPA monte jusqu'à 4 pods, puis redescend à 2 après 5 min de stabilisation.
    titre "Élasticité de l'API : charge CPU"
    kubectl -n "$NS" run charge-api --restart=Never --image=busybox:1.36 --labels=app=frontend --overrides='{"spec":{"securityContext":{"runAsNonRoot":true,"runAsUser":1000,"seccompProfile":{"type":"RuntimeDefault"}},"containers":[{"name":"charge-api","image":"busybox:1.36","command":["sh","-c","for i in 1 2 3 4 5 6 7 8; do (while :; do wget -q -O /dev/null http://api:8000/agents; done) & done; wait"],"readinessProbe":{"exec":{"command":["false"]}},"securityContext":{"allowPrivilegeEscalation":false,"capabilities":{"drop":["ALL"]}},"resources":{"requests":{"cpu":"50m"},"limits":{"cpu":"500m"}}}]}}' >/dev/null
    for _ in $(seq 1 30); do
      n=$(kubectl -n "$NS" get deploy api -o jsonpath='{.status.readyReplicas}')
      echo "  $(date +%T) api : $n pods, CPU $(kubectl -n "$NS" get hpa api -o jsonpath='{.status.currentMetrics[0].resource.current.averageUtilization}') %"
      [ "$n" -ge 4 ] && break; sleep 15
    done
    echo "  site pendant la charge : $(disponibilite 5)"
    kubectl -n "$NS" delete pod charge-api --now >/dev/null
    echo "  $(date +%T) charge retirée, retour à 2 pods attendu sous ~6 min"
    for _ in $(seq 1 40); do
      n=$(kubectl -n "$NS" get deploy api -o jsonpath='{.spec.replicas}')
      [ "$n" -le 2 ] && { echo "  $(date +%T) retour à 2 pods"; break; }; sleep 15
    done ;;

  sauvegarde)
    # Une sauvegarde ne vaut que si on sait la restaurer : copie de la base à un instant passé, puis comparaison.
    # La copie est un serveur temporaire, supprimé à la sortie (quelques centimes).
    titre "Restauration de la base à un instant passé (~20 min)"
    compter() {  # tâches dans la base du serveur $1, lues depuis un pod d'API : la base n'est joignable que du réseau privé
      kubectl -n "$NS" exec deploy/api -- env HOTE="$1" python -c "
import asyncio, os, re, asyncpg
async def m():
    u = os.environ['DATABASE_URL'].replace('+asyncpg', '').split('?')[0]
    c = await asyncpg.connect(re.sub(r'@[^/]+/', '@' + os.environ['HOTE'] + ':5432/', u), ssl='require')
    print(await c.fetchval('select count(*) from jobs'))
asyncio.run(m())" | tr -d '\r'
    }
    G=$(sortie groupe); SOURCE=$(sortie postgres)
    fqdn() { MSYS_NO_PATHCONV=1 az postgres flexible-server show -n "$1" -g "$G" --query fullyQualifiedDomainName -o tsv | tr -d '\r'; }
    HOTE=$(fqdn "$SOURCE")
    INSTANT=$(date -u +%Y-%m-%dT%H:%M:%SZ); avant=$(compter "$HOTE")
    echo "  $(date +%T) instant choisi : $avant tâches"
    simule; creer_taches 5; attendre_fin; reel
    echo "  $(date +%T) 5 tâches ajoutées : $(compter "$HOTE") tâches dans la base"
    # Azure ne restaure pas les toutes dernières minutes.
    sleep 360
    COPIE_BASE=pg-restauration-test
    MSYS_NO_PATHCONV=1 az postgres flexible-server restore -n "$COPIE_BASE" -g "$G" --source-server "$SOURCE" --restore-time "$INSTANT" -y -o none
    echo "  $(date +%T) copie restaurée : $(compter "$(fqdn "$COPIE_BASE")") tâches (attendu : $avant)" ;;

  worker)
    # Arrêt propre (SIGTERM) : ARQ remet la tâche en file, un autre worker reprend à la dernière étape enregistrée.
    titre "Worker supprimé pendant le traitement"
    simule; creer_taches 20
    P=$(pod_occupe)
    echo "  $(date +%T) suppression de $P, qui traite des tâches"; kubectl -n "$NS" delete pod "$P" --wait=false >/dev/null
    attendre_fin; reel ;;

  worker-brutal)
    # Vrai crash : dépasser la limite mémoire fait envoyer SIGKILL par le noyau, sans aucun arrêt propre.
    # ARQ ne redonne alors la tâche qu'après JOB_TIMEOUT + 10 s.
    titre "Worker tué brutalement (reprise après 70 s avec JOB_TIMEOUT=60)"
    kubectl -n "$NS" set env deploy/worker GENERATEUR=simule JOB_TIMEOUT=60 >/dev/null
    kubectl -n "$NS" rollout status deploy/worker --timeout=240s >/dev/null
    creer_taches 10
    P=$(pod_occupe)
    echo "  $(date +%T) crash mémoire de $P, qui traite des tâches"
    kubectl -n "$NS" exec "$P" -- python -c "b'x' * 2**31" >/dev/null 2>&1 || true
    sleep 3
    echo "  arrêt constaté : $(kubectl -n "$NS" get pod "$P" -o jsonpath='{.status.containerStatuses[0].lastState.terminated.reason}')"
    attendre_fin
    kubectl -n "$NS" set env deploy/worker GENERATEUR- JOB_TIMEOUT- >/dev/null
    kubectl -n "$NS" rollout status deploy/worker --timeout=240s >/dev/null ;;

  redis)
    # Workers en pause, tâches en attente dans Redis, redémarrage de Redis : la file doit survivre (AOF sur disque ZRS).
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
    P=$(kubectl -n "$NS" get pod -l app=api -o jsonpath='{.items[0].metadata.name}')
    kubectl -n "$NS" delete pod "$P" --wait=false >/dev/null
    disponibilite 15 ;;

  noeud)
    # Perte de l'unique nœud, simulée par un vidage : l'autoscaler crée un nœud, les pods y partent en respectant les PDB.
    # Traefik (1 réplica) attend ce nœud : la coupure mesurée ici est le prix d'un seul nœud hors pics.
    titre "Vidage de l'unique nœud"
    attendre_un_noeud
    N=$(kubectl get nodes -o jsonpath='{.items[0].metadata.name}')
    kubectl cordon "$N" >/dev/null
    kubectl drain "$N" --ignore-daemonsets --delete-emptydir-data --timeout=600s >/dev/null 2>&1 &
    VIDAGE=$!
    echo "  $(date +%T) vidage lancé"
    coupure_pendant "$VIDAGE"
    wait "$VIDAGE" || echo "  le vidage n'a pas fini dans le délai"
    disponibilite 10
    kubectl get nodes
    kubectl -n "$NS" get pods -o wide
    kubectl uncordon "$N" ;;

  ajout-noeud)
    # Une réservation trop grosse pour le nœud : l'autoscaler ajoute un 2e nœud, puis le rend 5 min après.
    titre "Élasticité des nœuds"
    attendre_un_noeud
    kubectl -n default create deployment reservation --image=registry.k8s.io/pause:3.10 >/dev/null
    kubectl -n default set resources deployment reservation --requests=cpu=1500m >/dev/null
    for _ in $(seq 1 24); do
      n=$(nombre_noeuds); echo "  $(date +%T) nœuds : $n"
      [ "$n" -ge 2 ] && break; sleep 20
    done
    kubectl -n default delete deployment reservation >/dev/null
    echo "  réservation retirée, retour à 1 nœud attendu sous ~10 min"
    echecs=0
    for _ in $(seq 1 45); do
      [ "$(nombre_noeuds)" -le 1 ] && { echo "  $(date +%T) retour à 1 nœud, $echecs échec(s) du site pendant l'attente"; break; }
      [ "$(code_site)" = 200 ] || echecs=$((echecs + 1))
      sleep 20
    done ;;

  base)
    # Base injoignable : l'api sort de l'équilibrage (503) sans être tuée, puis revient toute seule.
    titre "PostgreSQL arrêté puis relancé (~10 min)"
    BASE_ARRETEE=1
    MSYS_NO_PATHCONV=1 az postgres flexible-server stop -n "$(sortie postgres)" -g "$(sortie groupe)" -o none
    sleep 30; kubectl -n "$NS" get pods -l app=api; disponibilite 5
    MSYS_NO_PATHCONV=1 az postgres flexible-server start -n "$(sortie postgres)" -g "$(sortie groupe)" -o none
    BASE_ARRETEE=""
    kubectl -n "$NS" rollout status deploy/api --timeout=300s
    sleep 30; kubectl -n "$NS" get pods -l app=api; disponibilite 5 ;;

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
    # Remet le cluster en état normal après une interruption (réseau coupé, PC en veille) : le travail est fait à la sortie.
    titre "Retour à l'état normal"
    BASE_ARRETEE=1 ;;

  *) sed -n 3p "$0"; exit 1 ;;
esac
