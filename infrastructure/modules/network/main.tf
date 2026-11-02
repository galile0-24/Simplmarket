# Cours 4 : un VNet par région, un sous-réseau par niveau, NSG au moindre privilège, peering privé.

resource "azurerm_virtual_network" "application" {
  name                = "vnet-${var.nom_projet}"
  resource_group_name = var.groupe
  location            = var.region
  address_space       = [var.cidr_application]
  tags                = var.tags
}

resource "azurerm_subnet" "aks" {
  name                 = "snet-aks"
  resource_group_name  = var.groupe
  virtual_network_name = azurerm_virtual_network.application.name
  address_prefixes     = [var.cidr_aks]
}

# Sous-réseau de l'application : seul le web (80 et 443) entre depuis Internet.
# Les autres flux entrants sont refusés par les règles par défaut d'Azure.
resource "azurerm_network_security_group" "aks" {
  name                = "nsg-snet-aks"
  resource_group_name = var.groupe
  location            = var.region
  tags                = var.tags

  security_rule {
    name                       = "autoriser-web-depuis-internet"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_ranges    = ["80", "443"]
    source_address_prefix      = "Internet"
    destination_address_prefix = "*"
  }
}

resource "azurerm_subnet_network_security_group_association" "aks" {
  subnet_id                 = azurerm_subnet.aks.id
  network_security_group_id = azurerm_network_security_group.aks.id
}

resource "azurerm_virtual_network" "donnees" {
  name                = "vnet-${var.nom_projet}-data"
  resource_group_name = var.groupe
  location            = var.region_donnees
  address_space       = [var.cidr_donnees]
  tags                = var.tags
}

resource "azurerm_subnet" "db" {
  name                 = "snet-db"
  resource_group_name  = var.groupe
  virtual_network_name = azurerm_virtual_network.donnees.name
  address_prefixes     = [var.cidr_db]
  # Azure l'ajoute lui-même en créant la base : le déclarer garde un terraform plan vide.
  service_endpoints = ["Microsoft.Storage"]

  delegation {
    name = "postgresql"
    service_delegation {
      name    = "Microsoft.DBforPostgreSQL/flexibleServers"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
    }
  }
}

# Sous-réseau de la base : uniquement PostgreSQL, uniquement depuis les nœuds AKS.
resource "azurerm_network_security_group" "db" {
  name                = "nsg-snet-db"
  resource_group_name = var.groupe
  location            = var.region_donnees
  tags                = var.tags

  security_rule {
    name                       = "autoriser-postgres-depuis-aks"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "5432"
    source_address_prefix      = var.cidr_aks
    destination_address_prefix = var.cidr_db
  }

  security_rule {
    name                       = "refuser-tout-le-reste"
    priority                   = 4000
    direction                  = "Inbound"
    access                     = "Deny"
    protocol                   = "*"
    source_port_range          = "*"
    destination_port_range     = "*"
    source_address_prefix      = "*"
    destination_address_prefix = "*"
  }
}

resource "azurerm_subnet_network_security_group_association" "db" {
  subnet_id                 = azurerm_subnet.db.id
  network_security_group_id = azurerm_network_security_group.db.id
}

# Les nœuds AKS joignent la base par le réseau privé d'Azure, jamais par Internet.
resource "azurerm_virtual_network_peering" "vers_donnees" {
  name                         = "vers-data"
  resource_group_name          = var.groupe
  virtual_network_name         = azurerm_virtual_network.application.name
  remote_virtual_network_id    = azurerm_virtual_network.donnees.id
  allow_virtual_network_access = true
}

resource "azurerm_virtual_network_peering" "vers_application" {
  name                         = "vers-app"
  resource_group_name          = var.groupe
  virtual_network_name         = azurerm_virtual_network.donnees.name
  remote_virtual_network_id    = azurerm_virtual_network.application.id
  allow_virtual_network_access = true
}

# Le nom de la base n'est résolu qu'à l'intérieur des deux réseaux.
resource "azurerm_private_dns_zone" "postgres" {
  name                = "agence-db.postgres.database.azure.com"
  resource_group_name = var.groupe
  tags                = var.tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "application" {
  name                  = "lien-application"
  resource_group_name   = var.groupe
  private_dns_zone_name = azurerm_private_dns_zone.postgres.name
  virtual_network_id    = azurerm_virtual_network.application.id
  tags                  = var.tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "donnees" {
  name                  = "lien-donnees"
  resource_group_name   = var.groupe
  private_dns_zone_name = azurerm_private_dns_zone.postgres.name
  virtual_network_id    = azurerm_virtual_network.donnees.id
  tags                  = var.tags
}
