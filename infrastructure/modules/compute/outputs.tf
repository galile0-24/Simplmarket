output "nom" {
  value = azurerm_kubernetes_cluster.principal.name
}

output "identite_key_vault_client_id" {
  value = azurerm_kubernetes_cluster.principal.key_vault_secrets_provider[0].secret_identity[0].client_id
}

output "identite_key_vault_object_id" {
  value = azurerm_kubernetes_cluster.principal.key_vault_secrets_provider[0].secret_identity[0].object_id
}
