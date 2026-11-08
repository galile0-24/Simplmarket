# L'application dans le cluster : espaces de noms, secret, point d'entrée HTTPS, puis le chart de k8s/.

locals {
  racine = "${path.root}/.."
  # Pod Security « restricted » partout, sauf pour construire les images : Kaniko a besoin de root.
  espaces = { simplmarket = "restricted", traefik = "restricted", monitoring = "restricted", build = "baseline" }
  # Terraform ne relit pas un chart local : son empreinte, passée en valeur, déclenche la mise à jour.
  empreinte_chart = sha1(join("", [for f in sort(fileset("${local.racine}/k8s", "**")) : filesha1("${local.racine}/k8s/${f}")]))
}

resource "kubernetes_namespace_v1" "espace" {
  for_each = local.espaces

  metadata {
    name   = each.key
    labels = { "pod-security.kubernetes.io/enforce" = each.value }
  }
}

# Disque répliqué dans les 3 zones : Redis et Traefik le retrouvent, quel que soit le nœud où ils redémarrent.
resource "kubernetes_storage_class_v1" "zrs" {
  metadata {
    name = "ssd-zrs"
  }
  storage_provisioner    = "disk.csi.azure.com"
  parameters             = { skuName = "StandardSSD_ZRS" }
  reclaim_policy         = "Delete"
  volume_binding_mode    = "WaitForFirstConsumer"
  allow_volume_expansion = true
}

# Les secrets n'existent qu'ici et dans le state (Blob privé), jamais dans Git.
resource "kubernetes_secret_v1" "application" {
  metadata {
    name      = "simplmarket-secrets"
    namespace = kubernetes_namespace_v1.espace["simplmarket"].metadata[0].name
  }
  data = {
    DATABASE_URL       = var.database_url
    KEDA_PG_CONNECTION = var.keda_pg_connection
    GEMINI_API_KEY     = var.gemini_api_key
  }
}

# Internet -> Azure Load Balancer -> Traefik, qui sert le site en HTTPS avec un certificat Let's Encrypt.
resource "helm_release" "traefik" {
  name       = "traefik"
  namespace  = kubernetes_namespace_v1.espace["traefik"].metadata[0].name
  repository = "https://traefik.github.io/charts"
  chart      = "traefik"
  version    = "42.3.1"
  # Seules des Ingress standard sont utilisées : les CRD de Traefik sont inutiles.
  skip_crds = true

  values = [yamlencode({
    # Le load balancer sonde /ping sur le port 80 : Kubernetes sonde au même endroit.
    deployment          = { healthchecksPort = 8000 }
    additionalArguments = ["--ping.entrypoint=web"]
    # Le disque du certificat ne s'attache qu'à un nœud à la fois : l'ancien pod part avant que le nouveau démarre.
    updateStrategy = { type = "Recreate", rollingUpdate = null }
    ports = {
      web = { http = { redirections = { entryPoint = { to = "websecure", scheme = "https", permanent = true } } } }
    }
    # Utilisé par l'Ingress de l'application (k8s/templates/ingress.yaml).
    certificatesResolvers = { letsencrypt = { acme = { tlsChallenge = true, storage = "/data/acme.json" } } }
    # Certificat gardé sur disque : Let's Encrypt n'en délivre que 5 identiques par semaine.
    persistence = { enabled = true, size = "1Gi", storageClass = kubernetes_storage_class_v1.zrs.metadata[0].name }
    # Sans OnRootMismatch, chaque montage passe acme.json en 660 : Traefik exige 600 et ignore le certificat.
    podSecurityContext = { fsGroup = 65532, fsGroupChangePolicy = "OnRootMismatch" }
    providers          = { kubernetesCRD = { enabled = false } }
    service = {
      annotations = {
        # Nom DNS gratuit : <etiquette>.<région>.cloudapp.azure.com
        "service.beta.kubernetes.io/azure-dns-label-name" = var.etiquette_dns
        # Sonde HTTP du load balancer (cours 4) : un nœud où Traefik ne répond plus sort du trafic.
        "service.beta.kubernetes.io/port_80_health-probe_protocol"      = "http"
        "service.beta.kubernetes.io/port_80_health-probe_request-path"  = "/ping"
        "service.beta.kubernetes.io/port_443_health-probe_protocol"     = "http"
        "service.beta.kubernetes.io/port_443_health-probe_request-path" = "/ping"
        "service.beta.kubernetes.io/port_443_health-probe_port"         = "80"
      }
    }
    global    = { checkNewVersion = false }
    log       = { level = "WARN" }
    resources = { requests = { cpu = "50m", memory = "64Mi" }, limits = { cpu = "500m", memory = "256Mi" } }
  })]
}

# Le chart de k8s/ : frontend, api, workers, Redis, autoscaling, budgets de disponibilité, NetworkPolicies.
resource "helm_release" "application" {
  name      = "simplmarket"
  namespace = kubernetes_namespace_v1.espace["simplmarket"].metadata[0].name
  chart     = "${local.racine}/k8s"
  # Attend que les pods soient prêts : un déploiement dont l'application ne démarre pas échoue.
  timeout = 600

  values = [yamlencode({
    registre = var.acr_serveur
    versions = local.versions
    domaine  = var.domaine
    # L'empreinte d'un secret de 32 caractères aléatoires ne permet pas de le retrouver.
    empreinteSecrets = nonsensitive(sha256(jsonencode(kubernetes_secret_v1.application.data)))
    empreinteChart   = local.empreinte_chart
  })]

  depends_on = [kubernetes_job_v1.image, helm_release.traefik]
}
