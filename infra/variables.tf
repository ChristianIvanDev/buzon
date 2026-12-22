variable "nombre" {
  description = "Prefijo de todos los recursos."
  type        = string
  default     = "buzon"
}

variable "region" {
  type    = string
  default = "us-east-1"
}

variable "simulador" {
  description = "Verdadero al aplicar contra Moto en vez de AWS."
  type        = bool
  default     = false
}

variable "intentos" {
  description = "Veces que se intenta un mensaje antes de apartarlo para revisión."
  type        = number
  default     = 5
}

variable "dias_rechazados" {
  description = "Días que se conserva un archivo rechazado."
  type        = number
  default     = 30
}
