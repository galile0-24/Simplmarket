output "url_site" {
  description = "Adresse du site."
  value       = "https://${local.domaine}"
}

output "groupe" {
  description = "Groupe de ressources de l'application."
  value       = azurerm_resource_group.principal.name
}

output "aks" {
  description = "Nom du cluster AKS."
  value       = module.compute.nom
}

output "postgres" {
  description = "Nom du serveur PostgreSQL."
  value       = module.storage.postgres_nom
}

output "kubectl" {
  description = "Connexion de kubectl au cluster."
  value       = "az aks get-credentials -g ${azurerm_resource_group.principal.name} -n ${module.compute.nom}"
}

output "grafana" {
  description = "Accès à Grafana, qui n'est pas exposé sur Internet."
  value       = "kubectl -n monitoring port-forward svc/grafana 3000:80, puis http://localhost:3000 (admin, mot de passe : terraform output -raw mot_de_passe_grafana)"
}

output "mot_de_passe_grafana" {
  value     = module.app.mot_de_passe_grafana
  sensitive = true
}
