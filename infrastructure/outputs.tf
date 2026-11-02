output "groupe" {
  description = "Groupe de ressources de l'application."
  value       = azurerm_resource_group.principal.name
}

output "aks" {
  description = "Nom du cluster AKS."
  value       = module.compute.nom
}

output "acr" {
  description = "Nom du registre d'images."
  value       = module.storage.acr_nom
}

output "acr_serveur" {
  description = "Adresse du registre d'images."
  value       = module.storage.acr_serveur
}

output "postgres" {
  description = "Nom du serveur PostgreSQL."
  value       = module.storage.postgres_nom
}

output "key_vault" {
  description = "Nom du coffre de secrets."
  value       = module.secrets.key_vault_nom
}

output "tenant_id" {
  description = "Annuaire Azure du coffre."
  value       = module.secrets.tenant_id
}

output "identite_key_vault_client_id" {
  description = "Identité du module Key Vault d'AKS, utilisée par les SecretProviderClass."
  value       = module.compute.identite_key_vault_client_id
}

output "dns_label" {
  description = "Nom DNS posé sur l'IP publique."
  value       = local.dns_label
}

output "fqdn" {
  description = "Nom de domaine complet du site."
  value       = "${local.dns_label}.${var.region}.cloudapp.azure.com"
}

output "url_site" {
  description = "Adresse du site."
  value       = "https://${local.dns_label}.${var.region}.cloudapp.azure.com"
}

output "identifiant_site" {
  description = "Identifiant du site."
  value       = module.secrets.identifiant_site
}

output "mot_de_passe_site" {
  description = "Mot de passe du site : terraform output -raw mot_de_passe_site"
  value       = module.secrets.mot_de_passe_site
  sensitive   = true
}
