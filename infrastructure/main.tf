locals {
  tags = {
    projet   = var.nom_projet
    owner    = var.owner
    gere_par = "terraform"
  }
  dns_label = "${var.nom_projet}-${var.suffixe}"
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
  taille         = var.taille_postgres
  subnet_db_id   = module.network.subnet_db_id
  zone_dns_id    = module.network.zone_dns_id
  tags           = local.tags

  # La base ne doit se créer qu'une fois son nom résoluble depuis les deux réseaux.
  depends_on = [module.network]
}

module "compute" {
  source = "./modules/compute"

  nom_projet         = var.nom_projet
  groupe             = azurerm_resource_group.principal.name
  region             = var.region
  taille_noeud       = var.taille_noeud
  noeuds_min         = var.noeuds_min
  noeuds_max         = var.noeuds_max
  disque_noeud_go    = var.disque_noeud_go
  pods_par_noeud     = var.pods_par_noeud
  zones              = var.zones
  ips_api_autorisees = var.ips_api_autorisees
  subnet_aks_id      = module.network.subnet_aks_id
  acr_id             = module.storage.acr_id
  tags               = local.tags
}

module "secrets" {
  source = "./modules/secrets"

  nom_projet            = var.nom_projet
  suffixe               = var.suffixe
  groupe                = azurerm_resource_group.principal.name
  region                = var.region
  identite_key_vault_id = module.compute.identite_key_vault_object_id
  database_url          = module.storage.database_url
  keda_pg_connection    = module.storage.keda_pg_connection
  gemini_api_key        = var.gemini_api_key
  anthropic_api_key     = var.anthropic_api_key
  tags                  = local.tags
}
