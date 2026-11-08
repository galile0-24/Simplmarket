# Supervision : Prometheus collecte les métriques de l'api, des workers, de Traefik et le CPU des conteneurs ;
# Grafana les affiche. Version minimale pour tenir sur un seul nœud : sans alertes, sans disque, 2 jours d'historique.

locals {
  conteneur_restreint = { allowPrivilegeEscalation = false, readOnlyRootFilesystem = true, capabilities = { drop = ["ALL"] } }

  # Le tableau de bord demandé par le README : [titre, requête PromQL, légende].
  panneaux = [
    ["Tâches en file", "max(jobs_en_file)", "en file"],
    ["Pods prêts", "count by (app) (up{app=~\"api|worker\"} == 1)", "{{app}}"],
    ["Tâches terminées par agent (5 min)", "sum by (agent) (increase(jobs_finis_total{statut=\"termine\"}[5m]))", "{{agent}}"],
    ["Tâches en échec (15 min)", "sum(increase(jobs_finis_total{statut=\"echec\"}[15m]))", "échecs"],
    ["Reprises après une panne (15 min)", "sum(increase(jobs_repris_total[15m]))", "reprises"],
    ["Durée des étapes, 90e centile (s)", "histogram_quantile(0.9, sum by (le, etape) (rate(duree_etape_secondes_bucket[5m])))", "{{etape}}"],
    ["Requêtes HTTPS par seconde", "sum by (code) (rate(traefik_entrypoint_requests_total{entrypoint=\"websecure\"}[2m]))", "{{code}}"],
    ["CPU par pod (cœurs)", "sum by (pod) (rate(container_cpu_usage_seconds_total{namespace=\"simplmarket\", container!=\"\"}[2m]))", "{{pod}}"],
  ]
  source = { type = "prometheus", uid = "prometheus" }
  tableau_de_bord = jsonencode({
    title   = "Simplmarket"
    uid     = "simplmarket"
    refresh = "10s"
    time    = { from = "now-1h", to = "now" }
    panels = [for i, p in local.panneaux : {
      id         = i + 1
      type       = "timeseries"
      title      = p[0]
      datasource = local.source
      gridPos    = { x = (i % 2) * 12, y = floor(i / 2) * 8, w = 12, h = 8 }
      targets    = [{ refId = "A", datasource = local.source, expr = p[1], legendFormat = p[2] }]
    }]
  })
}

resource "helm_release" "prometheus" {
  name       = "prometheus"
  namespace  = kubernetes_namespace_v1.espace["monitoring"].metadata[0].name
  repository = "https://prometheus-community.github.io/helm-charts"
  chart      = "prometheus"
  version    = "29.45.1"

  values = [yamlencode({
    alertmanager               = { enabled = false }
    "kube-state-metrics"       = { enabled = false }
    "prometheus-node-exporter" = { enabled = false }
    "prometheus-pushgateway"   = { enabled = false }
    # Seuls restent les pods annotés prometheus.io/scrape et le CPU des conteneurs (cAdvisor).
    scrapeConfigs = { for job in [
      "prometheus", "kubernetes-api-servers", "kubernetes-nodes", "kubernetes-service-endpoints",
      "kubernetes-service-endpoints-slow", "prometheus-pushgateway", "kubernetes-services", "kubernetes-pods-slow",
    ] : job => { enabled = false } }
    server = {
      global                   = { scrape_interval = "15s" }
      retention                = "2d"
      persistentVolume         = { enabled = false }
      securityContext          = { seccompProfile = { type = "RuntimeDefault" } }
      containerSecurityContext = local.conteneur_restreint
      resources                = { requests = { cpu = "50m", memory = "256Mi" }, limits = { cpu = "500m", memory = "512Mi" } }
    }
    configmapReload = { prometheus = {
      containerSecurityContext = local.conteneur_restreint
      resources                = { requests = { cpu = "5m", memory = "16Mi" }, limits = { cpu = "50m", memory = "32Mi" } }
    } }
  })]
}

resource "random_password" "grafana" {
  length  = 24
  special = false
}

# Pas exposé sur Internet : on y accède par kubectl port-forward (voir les sorties Terraform).
resource "helm_release" "grafana" {
  name       = "grafana"
  namespace  = kubernetes_namespace_v1.espace["monitoring"].metadata[0].name
  repository = "https://grafana-community.github.io/helm-charts"
  chart      = "grafana"
  version    = "14.4.0"

  values = [yamlencode({
    testFramework   = { enabled = false }
    "grafana.ini"   = { analytics = { check_for_updates = false, reporting_enabled = false } }
    securityContext = { seccompProfile = { type = "RuntimeDefault" } }
    resources       = { requests = { cpu = "25m", memory = "96Mi" }, limits = { cpu = "500m", memory = "256Mi" } }
    datasources = { "datasources.yaml" = { apiVersion = 1, datasources = [
      merge(local.source, { name = "Prometheus", url = "http://prometheus-server", isDefault = true })
    ] } }
    dashboardProviders = { "dashboardproviders.yaml" = { apiVersion = 1, providers = [
      { name = "default", type = "file", options = { path = "/var/lib/grafana/dashboards/default" } }
    ] } }
    dashboards = { default = { simplmarket = { json = local.tableau_de_bord } } }
  })]

  set_sensitive = [{ name = "adminPassword", value = random_password.grafana.result }]
}
