output "acr_id" {
  value = azurerm_container_registry.images.id
}

output "acr_serveur" {
  value = azurerm_container_registry.images.login_server
}

output "acr_push" {
  value = {
    utilisateur  = azurerm_container_registry_token.construction.name
    mot_de_passe = azurerm_container_registry_token_password.construction.password1[0].value
  }
  sensitive = true
}

output "postgres_nom" {
  value = azurerm_postgresql_flexible_server.principal.name
}

locals {
  serveur = azurerm_postgresql_flexible_server.principal.fqdn
  base    = azurerm_postgresql_flexible_server_database.agence.name
}

output "database_url" {
  description = "Connexion de l'application : TLS obligatoire."
  value       = "postgresql+asyncpg://${var.utilisateur}:${random_password.postgres.result}@${local.serveur}:5432/${local.base}?ssl=require"
  sensitive   = true
}

output "keda_pg_connection" {
  description = "Connexion au format libpq, pour le scaler PostgreSQL de KEDA."
  value       = "host=${local.serveur} port=5432 user=${var.utilisateur} password=${random_password.postgres.result} dbname=${local.base} sslmode=require"
  sensitive   = true
}
