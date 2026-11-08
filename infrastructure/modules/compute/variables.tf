variable "nom_projet" {
  type = string
}

variable "groupe" {
  type = string
}

variable "region" {
  type = string
}

variable "ips_api" {
  description = "Adresses autorisées à joindre l'API Kubernetes (CIDR)."
  type        = list(string)
  sensitive   = true

  # Pour AKS, une liste vide veut dire « ouvert à tout Internet ».
  validation {
    condition     = length(var.ips_api) > 0
    error_message = "Au moins une adresse est obligatoire : une liste vide ouvrirait l'API Kubernetes à tout Internet."
  }
}

variable "subnet_aks_id" {
  type = string
}

variable "acr_id" {
  type = string
}

variable "tags" {
  type = map(string)
}
