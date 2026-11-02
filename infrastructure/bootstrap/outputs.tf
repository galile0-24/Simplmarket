output "backend_hcl" {
  description = "Contenu du fichier infrastructure/backend.hcl, lu par terraform init."
  value       = <<-HCL
    resource_group_name  = "${azurerm_resource_group.state.name}"
    storage_account_name = "${azurerm_storage_account.state.name}"
  HCL
}
