variable "nom_projet" {
  description = "Nom du projet, utilisé dans le nom des ressources."
  type        = string
  default     = "simplmarket"
}

variable "suffixe" {
  description = "Suffixe des noms qui doivent être uniques dans tout Azure."
  type        = string
}

variable "region" {
  description = "Région du compte de stockage."
  type        = string
  default     = "belgiumcentral"
}
