output "acr_id" {
  value = azurerm_container_registry.images.id
}

output "acr_nom" {
  value = azurerm_container_registry.images.name
}

output "acr_serveur" {
  value = azurerm_container_registry.images.login_server
}

output "postgres_nom" {
  value = azurerm_postgresql_flexible_server.principal.name
}

locals {
  serveur = azurerm_postgresql_flexible_server.principal.fqdn
}

output "database_url" {
  description = "Connexion de l'application : TLS obligatoire."
  value       = "postgresql+asyncpg://${var.utilisateur}:${random_password.postgres.result}@${local.serveur}:5432/${azurerm_postgresql_flexible_server_database.agence.name}?ssl=require"
  sensitive   = true
}

output "keda_pg_connection" {
  description = "Connexion au format libpq, pour le scaler PostgreSQL de KEDA."
  value       = "host=${local.serveur} port=5432 user=${var.utilisateur} password=${random_password.postgres.result} dbname=${azurerm_postgresql_flexible_server_database.agence.name} sslmode=require"
  sensitive   = true
}
