terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.7"
    }
  }
}

provider "aws" {
  region            = var.region
  s3_use_path_style = var.simulador # el simulador no tiene un nombre de dominio por cubeta

  default_tags {
    tags = { proyecto = var.nombre }
  }
}
