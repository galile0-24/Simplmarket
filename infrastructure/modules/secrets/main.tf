# Les secrets vivent dans Key Vault : ni dans le code, ni dans Git, ni dans les manifestes Kubernetes.

data "azurerm_client_config" "courant" {}

resource "azurerm_key_vault" "principal" {
  name                       = "kv-${var.nom_projet}-${var.suffixe}"
  resource_group_name        = var.groupe
  location                   = var.region
  tenant_id                  = data.azurerm_client_config.courant.tenant_id
  sku_name                   = "standard"
  rbac_authorization_enabled = true
  soft_delete_retention_days = 7
  # Sans protection contre la purge : l'environnement est supprimé et recréé à chaque séance.
  purge_protection_enabled = false
  tags                     = var.tags
}

# L'utilisateur qui déploie écrit les secrets.
resource "azurerm_role_assignment" "ecriture" {
  scope                = azurerm_key_vault.principal.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = data.azurerm_client_config.courant.object_id
}

# AKS ne fait que les lire.
resource "azurerm_role_assignment" "lecture_aks" {
  scope                            = azurerm_key_vault.principal.id
  role_definition_name             = "Key Vault Secrets User"
  principal_id                     = var.identite_key_vault_id
  skip_service_principal_aad_check = true
}

# Un droit Azure met jusqu'à une minute à s'appliquer.
resource "time_sleep" "droits" {
  depends_on      = [azurerm_role_assignment.ecriture]
  create_duration = "60s"
}

resource "random_password" "site" {
  length  = 24
  special = false
}

locals {
  secrets = {
    "DATABASE-URL"       = var.database_url
    "KEDA-PG-CONNECTION" = var.keda_pg_connection
    "GEMINI-API-KEY"     = var.gemini_api_key
    # Key Vault refuse une valeur vide : inutile tant que GENERATEUR n'est pas « claude ».
    "ANTHROPIC-API-KEY" = var.anthropic_api_key != "" ? var.anthropic_api_key : "a-renseigner"
    # Format htpasswd, lu par nginx. random_password fournit lui-même l'empreinte bcrypt.
    "SITE-HTPASSWD" = "${var.identifiant_site}:${random_password.site.bcrypt_hash}"
  }
}

resource "azurerm_key_vault_secret" "tous" {
  # Les noms ne sont pas sensibles, seules les valeurs le sont : on peut les parcourir sans les révéler.
  for_each = nonsensitive(toset(keys(local.secrets)))

  name         = each.key
  value        = local.secrets[each.key]
  key_vault_id = azurerm_key_vault.principal.id
  depends_on   = [time_sleep.droits]
}
