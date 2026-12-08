terraform {
  # 1.11+ for write-only arguments and ephemeral resources: the database password never reaches the state or a plan.
  required_version = ">= 1.11"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 8.12"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.9"
    }
  }

  # Remote state in the GCS bucket bootstrap.sh creates. The bucket name is passed at init time:
  #   terraform init -backend-config=backend.hcl
  backend "gcs" {}
}

provider "google" {
  project = var.project_id
  region  = var.region

  # The Billing Budgets API needs a quota project when called with your own (user) credentials.
  user_project_override = true
  billing_project       = var.project_id

  default_labels = {
    app        = "openbyma"
    managed-by = "terraform"
  }
}
