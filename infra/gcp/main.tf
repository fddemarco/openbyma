# OpenBYMA on Google Cloud.
#
#   browser --HTTPS + Google sign-in (IAP)--> Cloud Run "openbyma" (API + UI) --+
#                                                                              +--TLS--> Neon Postgres (app database)
#   Cloud Scheduler (Sat 09:00 ART) --> Cloud Run job "openbyma-weekly" -------+
#                                       both read and write gs://<project>-openbyma-data (the warehouse snapshot)
#
# Only the Google accounts in var.web_allowed_emails get past IAP. The app database stays on Neon: its connection string
# lives in a Secret Manager secret that bootstrap.sh creates and fills (Terraform never sees the value), readable only
# by the app and the job.

data "google_project" "this" {}

locals {
  web_members = [for e in split(",", var.web_allowed_emails) : "user:${trimspace(e)}" if trimspace(e) != ""]
  services = [
    "run.googleapis.com",
    "iam.googleapis.com",
    "artifactregistry.googleapis.com",
    "iap.googleapis.com",
    "secretmanager.googleapis.com",
    "cloudscheduler.googleapis.com",
    "storage.googleapis.com",
    "billingbudgets.googleapis.com",
  ]
  job_name = "openbyma-weekly"
  job_path = "projects/${var.project_id}/locations/${var.region}/jobs/${local.job_name}"
  data_dir = "/tmp/openbyma" # Cloud Run's in-memory disk
  email    = nonsensitive(var.gmail_user != "")
}

resource "google_project_service" "this" {
  for_each           = toset(local.services)
  service            = each.value
  disable_on_destroy = false
}

# Created and filled by bootstrap.sh, so the connection string never passes through Terraform, its state or a plan.
data "google_secret_manager_secret" "database_url" {
  secret_id = var.database_url_secret
}

# Only when the weekly summary email is on (var.gmail_user set).
data "google_secret_manager_secret" "gmail_password" {
  count     = local.email ? 1 : 0
  secret_id = var.gmail_password_secret
}

# -- Warehouse snapshot: Parquet per table ---------------------------------------------------------------------------------

resource "google_storage_bucket" "data" {
  # checkov:skip=CKV_GCP_62:Access logs add cost for a one-user app; only the app's service accounts can read it.
  name                        = "${var.project_id}-openbyma-data"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced" # Yahoo's terms allow personal use only
  force_destroy               = false

  # Each weekly push replaces the snapshot; the previous four stay as noncurrent versions, for recovery.
  versioning {
    enabled = true
  }
  lifecycle_rule {
    condition {
      num_newer_versions = 4
      with_state         = "ARCHIVED"
    }
    action {
      type = "Delete"
    }
  }

  depends_on = [google_project_service.this]
}

# -- Images ------------------------------------------------------------------------------------------------------------------

# Built by .github/workflows/infra.yml on a release, tagged with the commit SHA. Tags are immutable; only the newest few
# are kept.
resource "google_artifact_registry_repository" "app" {
  # checkov:skip=CKV_GCP_84:Images hold only the app's code; Google-managed encryption.
  repository_id = "openbyma"
  location      = var.region
  format        = "DOCKER"
  description   = "OpenBYMA app images"

  docker_config {
    immutable_tags = true
  }

  cleanup_policy_dry_run = false
  cleanup_policies {
    id     = "keep-newest"
    action = "KEEP"
    most_recent_versions {
      keep_count = 3
    }
  }
  cleanup_policies {
    id     = "delete-older"
    action = "DELETE"
    condition {
      older_than = "0s"
    }
  }

  depends_on = [google_project_service.this]
}
