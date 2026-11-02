# Le Blob qui garde le state Terraform (cours 5 : remote backend chiffré, avec contrôle d'accès).
# À part de l'infrastructure : « terraform destroy » de l'application ne doit pas supprimer son propre state.
# Ce dossier garde son state en local (quelques identifiants, aucun secret) : il n'existe que pour démarrer.

terraform {
  required_version = ">= 1.9.8"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
  }
}

provider "azurerm" {
  resource_provider_registrations = "none"
  resource_providers_to_register  = ["Microsoft.Storage"]
  # Pas de clé d'accès au compte de stockage : uniquement l'identité Azure de l'utilisateur.
  storage_use_azuread = true
  features {}
}

data "azurerm_client_config" "courant" {}

resource "azurerm_resource_group" "state" {
  name     = "rg-${var.nom_projet}-tfstate"
  location = var.region
  tags     = { projet = var.nom_projet, gere_par = "terraform" }
}

resource "azurerm_storage_account" "state" {
  name                = "sttf${var.nom_projet}${var.suffixe}"
  resource_group_name = azurerm_resource_group.state.name
  location            = azurerm_resource_group.state.location
  account_tier        = "Standard"
  # LRS (cours 2) : le moins cher ; l'infrastructure se recrée et les versions protègent des erreurs.
  account_replication_type = "LRS"
  account_kind             = "StorageV2"
  access_tier              = "Hot"

  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = false

  blob_properties {
    # Une version par écriture : on peut revenir à un state précédent.
    versioning_enabled = true
    delete_retention_policy {
      days = 7
    }
    container_delete_retention_policy {
      days = 7
    }
  }

  tags = azurerm_resource_group.state.tags
}

# Accès au contenu du Blob : l'utilisateur qui déploie, et lui seul.
resource "azurerm_role_assignment" "utilisateur" {
  scope                = azurerm_storage_account.state.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = data.azurerm_client_config.courant.object_id
}

resource "azurerm_storage_container" "state" {
  name                  = "tfstate"
  storage_account_id    = azurerm_storage_account.state.id
  container_access_type = "private"
}

# Cycle de vie (cours 2) : les anciennes versions passent en Cool, puis sont supprimées.
resource "azurerm_storage_management_policy" "state" {
  storage_account_id = azurerm_storage_account.state.id

  rule {
    name    = "anciennes-versions-du-state"
    enabled = true

    filters {
      blob_types   = ["blockBlob"]
      prefix_match = ["tfstate/"]
    }

    actions {
      version {
        change_tier_to_cool_after_days_since_creation = 7
        delete_after_days_since_creation              = 30
      }
    }
  }
}
