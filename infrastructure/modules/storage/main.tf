# Cours 2 et 3 : registre d'images versionnées, et base managée sans IP publique.

resource "azurerm_container_registry" "images" {
  name                = "acr${var.nom_projet}${var.suffixe}"
  resource_group_name = var.groupe
  location            = var.region
  sku                 = "Basic"
  # Pas de compte partagé : AKS tire les images avec son identité.
  admin_enabled = false
  tags          = var.tags
}

resource "random_password" "postgres" {
  length  = 32
  special = false
  # Toutes les classes de caractères exigées par Azure, sans caractère à échapper dans une URL.
  min_upper   = 2
  min_lower   = 2
  min_numeric = 2
}

resource "azurerm_postgresql_flexible_server" "principal" {
  # La région figure dans le nom : Azure refuse de réutiliser un nom dans une autre région.
  name                = "pg-${var.nom_projet}-fr-${var.suffixe}"
  resource_group_name = var.groupe
  location            = var.region_donnees
  version             = "16"
  sku_name            = var.taille

  # Accès privé uniquement : sous-réseau délégué et zone DNS privée.
  public_network_access_enabled = false
  delegated_subnet_id           = var.subnet_db_id
  private_dns_zone_id           = var.zone_dns_id

  administrator_login    = var.utilisateur
  administrator_password = random_password.postgres.result

  storage_mb        = 32768
  auto_grow_enabled = true
  # Sauvegardes automatiques avec restauration à un instant donné.
  backup_retention_days        = 7
  geo_redundant_backup_enabled = false

  tags = var.tags

  lifecycle {
    # Azure choisit la zone selon sa capacité : ne pas recréer le serveur pour autant.
    ignore_changes = [zone]
  }
}

resource "azurerm_postgresql_flexible_server_database" "agence" {
  name      = var.base
  server_id = azurerm_postgresql_flexible_server.principal.id
  charset   = "UTF8"
  collation = "en_US.utf8"
}
