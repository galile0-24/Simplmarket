output "key_vault_nom" {
  value = azurerm_key_vault.principal.name
}

output "tenant_id" {
  value = azurerm_key_vault.principal.tenant_id
}

output "identifiant_site" {
  value = var.identifiant_site
}

output "mot_de_passe_site" {
  value     = random_password.site.result
  sensitive = true
}
