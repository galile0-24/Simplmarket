variable "images" {
  description = "Dossiers du dépôt qui deviennent une image (simplmarket-<nom>)."
  type        = set(string)
}

variable "acr_serveur" {
  type = string
}

variable "acr_push" {
  description = "Jeton du registre limité à l'écriture des images de l'application."
  type        = object({ utilisateur = string, mot_de_passe = string })
  sensitive   = true
}

variable "domaine" {
  description = "Nom de domaine du site."
  type        = string
}

variable "etiquette_dns" {
  description = "Partie du nom de domaine choisie par nous, posée sur l'IP publique du load balancer."
  type        = string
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
