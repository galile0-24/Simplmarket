# Le state contient des données sensibles (cours 5) : il vit dans un Blob privé, chiffré, accessible
# uniquement avec une identité Azure autorisée. Le nom du compte de stockage vient de backend.hcl,
# généré par azure/deploy.sh : terraform init -backend-config=backend.hcl
terraform {
  backend "azurerm" {
    container_name   = "tfstate"
    key              = "terraform.tfstate"
    use_azuread_auth = true
    use_cli          = true
  }
}
