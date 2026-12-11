terraform {
  required_version = ">= 1.8"

  required_providers {
    forgejo = {
      source  = "svalabs/forgejo"
      version = "1.7.0" # exact pin: CI-tested upstream against Forgejo 15 + 17; live is 15.0.12
    }
  }
}
