# Campus 24/7 on Google Cloud (phase 2). Plan and apply only after the owner approves the resources and their cost.
terraform {
  required_version = ">= 1.6"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = ">= 6.0, < 8.0"
    }
  }
  # State stays on the owner's machine (infra/gcp/terraform.tfstate, ignored by git). It holds resource ids, never the
  # provider key: secret values are added by the owner with gcloud, outside Terraform.
}

provider "google" {
  project = var.project_id
  region  = var.region
  zone    = var.zone
  # The budget API needs a quota project when Terraform runs with the owner's user credentials (ADC).
  user_project_override = true
  billing_project       = var.project_id
}
