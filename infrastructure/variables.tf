variable "subscription_id" {
  description = "Abonnement Azure (az account show --query id -o tsv)."
  type        = string
}

variable "nom_projet" {
  description = "Nom du projet, utilisé dans le nom des ressources."
  type        = string
  default     = "simplmarket"
}

variable "suffixe" {
  description = "Suffixe des noms qui doivent être uniques dans tout Azure (registre, base, DNS)."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9]{3,8}$", var.suffixe))
    error_message = "Le suffixe doit contenir de 3 à 8 lettres minuscules ou chiffres."
  }
}

variable "owner" {
  description = "Valeur du tag owner posé sur toutes les ressources."
  type        = string
}

# Azure for Students n'autorise que 5 régions, et ne propose pas les mêmes services dans chacune.
variable "region" {
  description = "Région de l'application : la seule où l'abonnement a une petite VM avec du quota."
  type        = string
  default     = "belgiumcentral"
}

variable "region_donnees" {
  description = "Région de PostgreSQL : belgiumcentral n'a pas de capacité pour les petites bases."
  type        = string
  default     = "francecentral"
}

variable "ips_api_supplementaires" {
  description = "Adresses (CIDR) autorisées sur l'API Kubernetes en plus de celle de la personne qui lance Terraform."
  type        = list(string)
  default     = []
  sensitive   = true
}

variable "budget_mensuel" {
  description = "Budget mensuel en dollars : e-mail à 50, 80 et 100 %."
  type        = number
  default     = 10
}

variable "email_alerte" {
  description = "Adresse des alertes de budget."
  type        = string
  sensitive   = true
}

variable "gemini_api_key" {
  description = "Clé de l'API Gemini."
  type        = string
  sensitive   = true
}
