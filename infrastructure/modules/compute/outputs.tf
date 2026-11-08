output "nom" {
  value = azurerm_kubernetes_cluster.principal.name
}

output "kube_config" {
  description = "Accès au cluster, pour les providers Kubernetes et Helm."
  value       = azurerm_kubernetes_cluster.principal.kube_config[0]
  sensitive   = true
}
