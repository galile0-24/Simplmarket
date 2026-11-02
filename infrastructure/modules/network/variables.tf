variable "nom_projet" {
  type = string
}

variable "groupe" {
  type = string
}

variable "region" {
  type = string
}

variable "region_donnees" {
  type = string
}

variable "tags" {
  type = map(string)
}

variable "cidr_application" {
  type    = string
  default = "10.0.0.0/16"
}

variable "cidr_aks" {
  type    = string
  default = "10.0.0.0/22"
}

variable "cidr_donnees" {
  description = "Ne doit chevaucher ni le réseau de l'application, ni les Services AKS (10.1.0.0/16)."
  type        = string
  default     = "10.2.0.0/16"
}

variable "cidr_db" {
  type    = string
  default = "10.2.0.0/24"
}
