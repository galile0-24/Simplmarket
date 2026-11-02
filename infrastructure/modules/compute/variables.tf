variable "nom_projet" {
  type = string
}

variable "groupe" {
  type = string
}

variable "region" {
  type = string
}

variable "taille_noeud" {
  type = string
}

variable "noeuds_min" {
  type = number
}

variable "noeuds_max" {
  type = number
}

variable "disque_noeud_go" {
  type = number
}

variable "pods_par_noeud" {
  type = number
}

variable "zones" {
  type = list(string)
}

variable "ips_api_autorisees" {
  type = list(string)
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
