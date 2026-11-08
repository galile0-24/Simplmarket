# Le state contient des données sensibles (cours 5) : il vit dans un Blob privé, accessible uniquement avec une
# identité Azure autorisée, jamais avec une clé. Ce stockage se crée une seule fois (DEPLOIEMENT.md).
terraform {
  backend "azurerm" {
    storage_account_name = "sttfsimplmarketwolxoj"
    container_name       = "tfstate"
    key                  = "terraform.tfstate"
    use_azuread_auth     = true
    use_cli              = true
  }
}
