terraform {
  required_version = ">= 1.11" # ephemeral variables (providers.tf)

  required_providers {
    forgejo = {
      source  = "svalabs/forgejo"
      version = "1.7.0" # exact pin: CI-tested upstream against Forgejo 15 + 17; live is 15.0.12
    }
    random = {
      source  = "hashicorp/random"
      version = "3.9.1" # the main root's pin
    }
  }
}
