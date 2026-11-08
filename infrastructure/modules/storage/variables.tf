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

variable "region_donnees" {
  type = string
}

variable "images" {
  description = "Images de l'application que la construction a le droit d'écrire."
  type        = set(string)
}

variable "subnet_db_id" {
  type = string
}

variable "zone_dns_id" {
  type = string
}

variable "tags" {
  type = map(string)
}

variable "utilisateur" {
  type    = string
  default = "agence"
}

variable "base" {
  type    = string
  default = "agence"
}
