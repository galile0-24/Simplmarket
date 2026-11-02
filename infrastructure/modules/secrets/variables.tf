variable "nom_projet" {
  type = string
}

variable "suffixe" {
  type = string
}

variable "groupe" {
  type = string
}

variable "region" {
  type = string
}

variable "identite_key_vault_id" {
  description = "Identité du module Key Vault d'AKS."
  type        = string
}

variable "identifiant_site" {
  description = "Identifiant de connexion au site."
  type        = string
  default     = "admin"
}

variable "database_url" {
  type      = string
  sensitive = true
}

variable "keda_pg_connection" {
  type      = string
  sensitive = true
}

variable "gemini_api_key" {
  type      = string
  sensitive = true
}

variable "anthropic_api_key" {
  type      = string
  sensitive = true
}

variable "tags" {
  type = map(string)
}
