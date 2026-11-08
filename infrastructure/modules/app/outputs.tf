output "mot_de_passe_grafana" {
  value     = random_password.grafana.result
  sensitive = true
}
