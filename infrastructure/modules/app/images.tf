# Les images sont construites dans le cluster par Kaniko : ni Docker sur le poste, ni ACR Tasks (refusé par
# l'abonnement étudiant). La version d'une image est l'empreinte de son code : elle n'est reconstruite que s'il change.

locals {
  # Ce qui n'entre pas dans l'image : le .dockerignore de chaque dossier, à toutes les profondeurs.
  exclus = { for nom in var.images : nom => flatten([
    for motif in compact(split("\n", file("${local.racine}/${nom}/.dockerignore"))) :
    [trimsuffix(motif, "/"), "**/${trimsuffix(motif, "/")}"]
  ]) }
  versions = { for nom in var.images : nom => substr(data.archive_file.code[nom].output_sha256, 0, 12) }
}

data "archive_file" "code" {
  for_each = var.images

  type        = "zip"
  source_dir  = "${local.racine}/${each.key}"
  excludes    = local.exclus[each.key]
  output_path = "${path.root}/.terraform/build/${each.key}.zip"
  # Mêmes droits sur tous les postes : le même code donne la même version, sous Windows comme sous Linux.
  output_file_mode = "0644"
}

resource "kubernetes_config_map_v1" "code" {
  for_each = var.images

  metadata {
    name      = "code-${each.key}-${local.versions[each.key]}"
    namespace = kubernetes_namespace_v1.espace["build"].metadata[0].name
  }
  binary_data = { "code.zip" = filebase64(data.archive_file.code[each.key].output_path) }
}

resource "kubernetes_secret_v1" "registre" {
  metadata {
    name      = "acr-push"
    namespace = kubernetes_namespace_v1.espace["build"].metadata[0].name
  }
  type = "kubernetes.io/dockerconfigjson"
  data = {
    ".dockerconfigjson" = jsonencode({ auths = { (var.acr_serveur) = {
      auth = base64encode("${var.acr_push.utilisateur}:${var.acr_push.mot_de_passe}")
    } } })
  }
}

resource "kubernetes_job_v1" "image" {
  for_each = var.images

  metadata {
    name      = "image-${each.key}-${local.versions[each.key]}"
    namespace = kubernetes_namespace_v1.espace["build"].metadata[0].name
  }

  spec {
    backoff_limit = 1
    template {
      metadata {}
      spec {
        restart_policy = "Never"

        init_container {
          name    = "code"
          image   = "busybox:1.37"
          command = ["unzip", "-q", "/code/code.zip", "-d", "/workspace"]
          volume_mount {
            name       = "code"
            mount_path = "/code"
          }
          volume_mount {
            name       = "workspace"
            mount_path = "/workspace"
          }
        }

        container {
          name  = "kaniko"
          image = "gcr.io/kaniko-project/executor:v1.23.2"
          args = [
            "--context=dir:///workspace",
            "--destination=${var.acr_serveur}/simplmarket-${each.key}:${local.versions[each.key]}",
            "--snapshot-mode=redo",
            "--use-new-run",
          ]
          resources {
            requests = { cpu = "250m", memory = "512Mi" }
            limits   = { cpu = "1500m", memory = "2Gi" }
          }
          volume_mount {
            name       = "workspace"
            mount_path = "/workspace"
          }
          volume_mount {
            name       = "registre"
            mount_path = "/kaniko/.docker"
          }
        }

        volume {
          name = "code"
          config_map {
            name = kubernetes_config_map_v1.code[each.key].metadata[0].name
          }
        }
        volume {
          name = "workspace"
          empty_dir {}
        }
        volume {
          name = "registre"
          secret {
            secret_name = kubernetes_secret_v1.registre.metadata[0].name
            items {
              key  = ".dockerconfigjson"
              path = "config.json"
            }
          }
        }
      }
    }
  }

  wait_for_completion = true
  timeouts {
    create = "20m"
  }
}
