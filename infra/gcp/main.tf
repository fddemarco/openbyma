# OpenBYMA on Google Cloud.
#
#   browser --HTTPS + Google sign-in (IAP)--> Cloud Run "openbyma" (API + UI) --+
#                                                                              +--Direct VPC egress--> Cloud SQL (private IP)
#   Cloud Scheduler (Sat 09:00 ART) --> Cloud Run job "openbyma-weekly" -------+
#                                       both read and write gs://<project>-openbyma-data (the warehouse snapshot)
#
# Only the Google accounts in var.web_allowed_emails get past IAP. The database has no public IP; the network accepts no
# ingress at all. Traffic to the internet (BYMA, Yahoo, Google APIs) leaves Cloud Run directly, so no Cloud NAT is needed.

data "google_project" "this" {}

locals {
  web_members = [for e in split(",", var.web_allowed_emails) : "user:${trimspace(e)}" if trimspace(e) != ""]
  services = [
    "compute.googleapis.com",
    "run.googleapis.com",
    "iam.googleapis.com",
    "artifactregistry.googleapis.com",
    "iap.googleapis.com",
    "sqladmin.googleapis.com",
    "servicenetworking.googleapis.com",
    "secretmanager.googleapis.com",
    "cloudscheduler.googleapis.com",
    "storage.googleapis.com",
    "billingbudgets.googleapis.com",
  ]
  job_name = "openbyma-weekly"
  job_path = "projects/${var.project_id}/locations/${var.region}/jobs/${local.job_name}"
  data_dir = "/tmp/openbyma" # Cloud Run's in-memory disk
  vpc_access = {
    network    = google_compute_network.main.id
    subnetwork = google_compute_subnetwork.main.id
  }
}

resource "google_project_service" "this" {
  for_each           = toset(local.services)
  service            = each.value
  disable_on_destroy = false
}

# -- Network: private, no ingress ----------------------------------------------------------------------------------------

resource "google_compute_network" "main" {
  name                    = "openbyma"
  auto_create_subnetworks = false
  depends_on              = [google_project_service.this]
}

resource "google_compute_subnetwork" "main" {
  # checkov:skip=CKV_GCP_26:Flow logs add Cloud Logging cost for a one-user app; the network admits no ingress.
  name          = "openbyma-${var.region}"
  network       = google_compute_network.main.id
  region        = var.region
  ip_cidr_range = "10.20.0.0/24" # Cloud Run's Direct VPC egress addresses

  private_ip_google_access = true
}

# VPC networks deny ingress by default; this says so explicitly, so a rule added later has to outrank it on purpose.
resource "google_compute_firewall" "deny_all_ingress" {
  name          = "openbyma-deny-all-ingress"
  network       = google_compute_network.main.id
  direction     = "INGRESS"
  priority      = 65534
  source_ranges = ["0.0.0.0/0"]

  deny {
    protocol = "all"
  }
}

# Cloud SQL's private IP lives in a Google-managed network peered with ours (private services access).
resource "google_compute_global_address" "sql_range" {
  name          = "openbyma-sql"
  purpose       = "VPC_PEERING"
  address_type  = "INTERNAL"
  prefix_length = 20
  network       = google_compute_network.main.id
}

resource "google_service_networking_connection" "sql" {
  network                 = google_compute_network.main.id
  service                 = "servicenetworking.googleapis.com"
  reserved_peering_ranges = [google_compute_global_address.sql_range.name]
  # Deleting the peering fails while Cloud SQL still holds addresses in it; leave it to go with the network.
  deletion_policy = "ABANDON"
}

# -- App database: Cloud SQL Postgres (pipelines, runs, CEDEAR mapping) ----------------------------------------------------

resource "google_sql_database_instance" "main" {
  # checkov:skip=CKV_GCP_79:POSTGRES_17 is the current major version; the check lags behind new releases.
  # checkov:skip=CKV_GCP_110:pgAudit needs the extension created in the database; log_statement=ddl covers schema changes.
  # checkov:skip=CKV2_GCP_13:log_duration logs every statement; Cloud Logging cost for no gain in a one-user app.
  # checkov:skip=CKV_GCP_6:ssl_mode ENCRYPTED_ONLY: connections are encrypted; clients are not issued certificates.
  name                = "openbyma"
  database_version    = "POSTGRES_17"
  region              = var.region
  deletion_protection = true # the run history and the manual CEDEAR mappings live here

  settings {
    tier                        = var.db_tier
    edition                     = "ENTERPRISE"
    availability_type           = "ZONAL"
    disk_type                   = "PD_SSD"
    disk_size                   = 10
    disk_autoresize             = true
    disk_autoresize_limit       = 20
    deletion_protection_enabled = true

    ip_configuration {
      ipv4_enabled    = false # no public IP: reachable only from the VPC
      private_network = google_compute_network.main.id
      ssl_mode        = "ENCRYPTED_ONLY"
    }

    backup_configuration {
      enabled    = true
      start_time = "07:00" # UTC; 04:00 in Buenos Aires
      backup_retention_settings {
        retained_backups = 7
      }
    }

    database_flags {
      name  = "log_checkpoints"
      value = "on"
    }
    database_flags {
      name  = "log_connections"
      value = "on"
    }
    database_flags {
      name  = "log_disconnections"
      value = "on"
    }
    database_flags {
      name  = "log_lock_waits"
      value = "on"
    }
    database_flags {
      name  = "log_min_messages"
      value = "error"
    }
    database_flags {
      name  = "log_temp_files"
      value = "0"
    }
    database_flags {
      name  = "log_min_duration_statement"
      value = "-1"
    }
    database_flags {
      name  = "log_min_error_statement"
      value = "error"
    }
    database_flags {
      name  = "log_hostname"
      value = "on"
    }
    database_flags {
      name  = "log_error_verbosity"
      value = "default"
    }
    database_flags {
      name  = "log_statement"
      value = "ddl"
    }
  }

  depends_on = [google_service_networking_connection.sql]
}

resource "google_sql_database" "app" {
  name     = "openbyma"
  instance = google_sql_database_instance.main.name
}

# A fresh random password on every run, but sent to Cloud SQL and Secret Manager only when db_password_version changes:
# write-only arguments keep it out of the state and the plan.
ephemeral "random_password" "db" {
  length  = 32
  special = false # it goes into a URL
}

resource "google_sql_user" "app" {
  name                = "openbyma"
  instance            = google_sql_database_instance.main.name
  password_wo         = ephemeral.random_password.db.result
  password_wo_version = var.db_password_version
}

resource "google_secret_manager_secret" "database_url" {
  # checkov:skip=CKV_GCP_128:Google-managed encryption; the secret only reaches a database with no public IP.
  secret_id = "openbyma-database-url"

  replication {
    user_managed {
      replicas {
        location = var.region
      }
    }
  }

  depends_on = [google_project_service.this]
}

resource "google_secret_manager_secret_version" "database_url" {
  secret                 = google_secret_manager_secret.database_url.id
  secret_data_wo         = "postgresql://${google_sql_user.app.name}:${ephemeral.random_password.db.result}@${google_sql_database_instance.main.private_ip_address}:5432/${google_sql_database.app.name}?sslmode=require"
  secret_data_wo_version = var.db_password_version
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
