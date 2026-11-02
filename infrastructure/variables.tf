variable "nom_projet" {
  description = "Nom du projet, utilisé dans le nom des ressources."
  type        = string
  default     = "simplmarket"
}

variable "suffixe" {
  description = "Suffixe des noms qui doivent être uniques dans tout Azure (registre, coffre, base, DNS)."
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
  description = "Région de PostgreSQL : belgiumcentral n'a pas de capacité Burstable."
  type        = string
  default     = "francecentral"
}

variable "taille_noeud" {
  description = "Taille des nœuds AKS : la moins chère autorisée par l'abonnement."
  type        = string
  default     = "Standard_D2as_v4"
}

variable "noeuds_min" {
  description = "Nombre minimal de nœuds."
  type        = number
  default     = 1
}

variable "noeuds_max" {
  description = "Nombre maximal de nœuds (le quota de l'abonnement limite à 2)."
  type        = number
  default     = 2
}

variable "disque_noeud_go" {
  description = "Taille du disque système éphémère : doit tenir dans le cache de la VM (50 Go pour D2as_v4)."
  type        = number
  default     = 48
}

variable "pods_par_noeud" {
  description = "Pods max par nœud : AKS réserve de la mémoire en proportion (250 par défaut)."
  type        = number
  default     = 60
}

variable "zones" {
  description = "Zones de disponibilité des nœuds."
  type        = list(string)
  default     = ["1", "2", "3"]
}

variable "ips_api_autorisees" {
  description = "Adresses autorisées à joindre l'API Kubernetes (CIDR). Fournies par azure/deploy.sh, jamais écrites dans le code."
  type        = list(string)
  sensitive   = true

  # Pour AKS, une liste vide veut dire « ouvert à tout Internet ».
  validation {
    condition     = length(var.ips_api_autorisees) > 0
    error_message = "Au moins une adresse est obligatoire : une liste vide ouvrirait l'API Kubernetes à tout Internet."
  }
}

variable "taille_postgres" {
  description = "Taille du serveur PostgreSQL."
  type        = string
  default     = "B_Standard_B1ms"
}

variable "budget_mensuel" {
  description = "Budget mensuel en dollars : e-mail à 50, 80 et 100 %."
  type        = number
  default     = 10
}

variable "email_alerte" {
  description = "Adresse des alertes de budget. Fournie par azure/deploy.sh, jamais écrite dans le code."
  type        = string
  sensitive   = true
}

variable "gemini_api_key" {
  description = "Clé de l'API Gemini."
  type        = string
  sensitive   = true
}

variable "anthropic_api_key" {
  description = "Clé de l'API Claude (facultative : seulement avec GENERATEUR=claude)."
  type        = string
  sensitive   = true
  default     = ""
}
