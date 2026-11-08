# terraform apply crée tout : réseau, base, registre, cluster, images, application et supervision.
# terraform destroy supprime tout.

locals {
  tags = {
    projet   = var.nom_projet
    owner    = var.owner
    gere_par = "terraform"
  }
  images        = toset(["backend", "frontend"])
  etiquette_dns = "${var.nom_projet}-${var.suffixe}"
  domaine       = "${local.etiquette_dns}.${var.region}.cloudapp.azure.com"
  cluster       = module.compute.kube_config
}

# Moindre privilège : l'API Kubernetes n'accepte que l'adresse de la personne (ou du runner) qui lance Terraform.
data "http" "mon_ip" {
  url = "https://api.ipify.org"

  lifecycle {
    postcondition {
      condition     = self.status_code == 200
      error_message = "Adresse IP publique introuvable : elle sert à autoriser l'accès à l'API Kubernetes."
    }
  }
}

resource "azurerm_resource_group" "principal" {
  name     = "rg-${var.nom_projet}"
  location = var.region
  tags     = local.tags
}

# Service mesuré (cours 1) : prévenu tôt si un environnement a été oublié allumé.
resource "azurerm_consumption_budget_resource_group" "principal" {
  name              = "budget-${var.nom_projet}"
  resource_group_id = azurerm_resource_group.principal.id
  amount            = var.budget_mensuel
  time_grain        = "Monthly"

  time_period {
    start_date = formatdate("YYYY-MM-01'T'00:00:00Z", timestamp())
  }

  dynamic "notification" {
    for_each = [50, 80, 100]
    content {
      enabled        = true
      threshold      = notification.value
      operator       = "GreaterThan"
      contact_emails = [var.email_alerte]
    }
  }

  lifecycle {
    ignore_changes = [time_period]
  }
}

module "network" {
  source = "./modules/network"

  nom_projet     = var.nom_projet
  groupe         = azurerm_resource_group.principal.name
  region         = var.region
  region_donnees = var.region_donnees
  tags           = local.tags
}

module "storage" {
  source = "./modules/storage"

  nom_projet     = var.nom_projet
  suffixe        = var.suffixe
  groupe         = azurerm_resource_group.principal.name
  region         = var.region
  region_donnees = var.region_donnees
  images         = local.images
  subnet_db_id   = module.network.subnet_db_id
  zone_dns_id    = module.network.zone_dns_id
  tags           = local.tags

  # La base ne doit se créer qu'une fois son nom résoluble depuis les deux réseaux.
  depends_on = [module.network]
}

module "compute" {
  source = "./modules/compute"

  nom_projet    = var.nom_projet
  groupe        = azurerm_resource_group.principal.name
  region        = var.region
  ips_api       = concat(["${chomp(data.http.mon_ip.response_body)}/32"], var.ips_api_supplementaires)
  subnet_aks_id = module.network.subnet_aks_id
  acr_id        = module.storage.acr_id
  tags          = local.tags
}

module "app" {
  source = "./modules/app"

  images             = local.images
  acr_serveur        = module.storage.acr_serveur
  acr_push           = module.storage.acr_push
  domaine            = local.domaine
  etiquette_dns      = local.etiquette_dns
  database_url       = module.storage.database_url
  keda_pg_connection = module.storage.keda_pg_connection
  gemini_api_key     = var.gemini_api_key
}
