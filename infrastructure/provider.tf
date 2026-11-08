terraform {
  required_version = ">= 1.9.8"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 3.0"
    }
    helm = {
      source  = "hashicorp/helm"
      version = "~> 3.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
    http = {
      source  = "hashicorp/http"
      version = "~> 3.4"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.7"
    }
  }
}

provider "azurerm" {
  subscription_id = var.subscription_id
  # Uniquement les services utilisés : l'abonnement étudiant refuse d'en enregistrer certains autres.
  resource_provider_registrations = "none"
  resource_providers_to_register = [
    "Microsoft.Compute",
    "Microsoft.Consumption",
    "Microsoft.ContainerRegistry",
    "Microsoft.ContainerService",
    "Microsoft.DBforPostgreSQL",
    "Microsoft.ManagedIdentity",
    "Microsoft.Network",
    "Microsoft.Storage",
  ]
  features {}
}

# Kubernetes et Helm se connectent au cluster créé dans la même exécution.
provider "kubernetes" {
  host                   = local.cluster.host
  client_certificate     = base64decode(local.cluster.client_certificate)
  client_key             = base64decode(local.cluster.client_key)
  cluster_ca_certificate = base64decode(local.cluster.cluster_ca_certificate)
}

provider "helm" {
  kubernetes = {
    host                   = local.cluster.host
    client_certificate     = base64decode(local.cluster.client_certificate)
    client_key             = base64decode(local.cluster.client_key)
    cluster_ca_certificate = base64decode(local.cluster.cluster_ca_certificate)
  }
}
