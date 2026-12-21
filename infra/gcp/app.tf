# The two apps (Cloud Run services, each behind IAP), the weekly load (Cloud Run job + Cloud Scheduler) and who may do
# what. The admin app (loads, dbt, the snapshot, the CEDEAR mapping) and the user app (each person's holdings, alerts
# and strategies) run as different service accounts, behind different allow-lists, from different entry points.

# -- Identities: one per workload, each with only what it uses ---------------------------------------------------------------

# Created by bootstrap.sh, which also lets the deployer "act as" each of them (and no other account). Terraform only
# looks them up, so the deployer needs no role that creates service accounts or changes who may use them.
data "google_service_account" "admin" {
  account_id = "openbyma-admin"
}

data "google_service_account" "app" {
  account_id = "openbyma-app"
}

data "google_service_account" "weekly" {
  account_id = "openbyma-weekly"
}

data "google_service_account" "scheduler" {
  account_id = "openbyma-scheduler"
}

# Terraform made these before bootstrap.sh did: forget them without deleting the accounts or the deployer's grants.
removed {
  from = google_service_account.admin
  lifecycle {
    destroy = false
  }
}

removed {
  from = google_service_account.app
  lifecycle {
    destroy = false
  }
}

removed {
  from = google_service_account.weekly
  lifecycle {
    destroy = false
  }
}

removed {
  from = google_service_account.scheduler
  lifecycle {
    destroy = false
  }
}

removed {
  from = google_service_account_iam_member.deployer_acts_as
  lifecycle {
    destroy = false
  }
}

locals {
  # Read the app database: both apps and the job.
  database_readers = {
    admin  = data.google_service_account.admin
    app    = data.google_service_account.app
    weekly = data.google_service_account.weekly
  }
  # Replace the snapshot: the admin app (Data sync) and the job. The user app only restores it.
  snapshot_writers = {
    admin  = data.google_service_account.admin
    weekly = data.google_service_account.weekly
  }
  # Send alerts and summaries: the user app (Send now, Check now) and the job.
  senders = {
    app    = data.google_service_account.app
    weekly = data.google_service_account.weekly
  }
  # The audience IAP signs into each app's JWT, which the app checks.
  admin_audience = "/projects/${data.google_project.this.number}/locations/${var.region}/services/${local.admin_name}"
  user_audience  = "/projects/${data.google_project.this.number}/locations/${var.region}/services/${local.user_name}"
}

resource "google_storage_bucket_iam_member" "snapshot" {
  for_each = local.snapshot_writers
  bucket   = google_storage_bucket.data.name
  role     = "roles/storage.objectUser"
  member   = "serviceAccount:${each.value.email}"
}

# The user app restores the snapshot at start and can't change it.
resource "google_storage_bucket_iam_member" "snapshot_reader" {
  bucket = google_storage_bucket.data.name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${data.google_service_account.app.email}"
}

resource "google_secret_manager_secret_iam_member" "database_url" {
  for_each  = local.database_readers
  secret_id = data.google_secret_manager_secret.database_url.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${each.value.email}"
}

resource "google_secret_manager_secret_iam_member" "gmail_password" {
  for_each  = local.email ? local.senders : {}
  secret_id = data.google_secret_manager_secret.gmail_password[0].id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${each.value.email}"
}

resource "google_secret_manager_secret_iam_member" "telegram_token" {
  for_each  = local.telegram ? local.senders : {}
  secret_id = data.google_secret_manager_secret.telegram_token[0].id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${each.value.email}"
}

# The admin app's Recover button starts the job with SOURCES / RECOVER_FROM / RECOVER_TO overrides.
resource "google_cloud_run_v2_job_iam_member" "admin_runs_weekly" {
  name     = google_cloud_run_v2_job.weekly.name
  location = google_cloud_run_v2_job.weekly.location
  role     = "roles/run.jobsExecutorWithOverrides"
  member   = "serviceAccount:${data.google_service_account.admin.email}"
}

# The admin app starts each load as an execution of the run job ("run <id>", "chain" arguments).
resource "google_cloud_run_v2_job_iam_member" "admin_runs_loads" {
  name     = google_cloud_run_v2_job.run.name
  location = google_cloud_run_v2_job.run.location
  role     = "roles/run.jobsExecutorWithOverrides"
  member   = "serviceAccount:${data.google_service_account.admin.email}"
}

# Before starting a load, the admin app lists both jobs' executions: one load at a time, since the last snapshot push wins.
resource "google_cloud_run_v2_job_iam_member" "admin_watches_jobs" {
  for_each = { weekly = google_cloud_run_v2_job.weekly, run = google_cloud_run_v2_job.run }
  name     = each.value.name
  location = each.value.location
  role     = "roles/run.viewer"
  member   = "serviceAccount:${data.google_service_account.admin.email}"
}

resource "google_cloud_run_v2_job_iam_member" "scheduler_runs_weekly" {
  name     = google_cloud_run_v2_job.weekly.name
  location = google_cloud_run_v2_job.weekly.location
  role     = "roles/run.invoker"
  member   = "serviceAccount:${data.google_service_account.scheduler.email}"
}

# -- The admin app: loads, dbt, the snapshot, the CEDEAR mapping ---------------------------------------------------------------

resource "google_cloud_run_v2_service" "admin" {
  name                = local.admin_name
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL" # reachable, but IAP admits only signed-in admins
  iap_enabled         = true
  deletion_protection = false

  template {
    service_account = data.google_service_account.admin.email
    timeout         = "900s" # a pipeline or dbt run started from the UI

    scaling {
      min_instance_count = 0 # free when idle; the first page after a pause waits for the snapshot restore
      max_instance_count = 1 # one DuckDB writer, and the warehouse lives in the instance's memory
    }

    containers {
      image   = var.image
      command = ["uvicorn"]
      args    = ["app.admin_api.main:app", "--host", "0.0.0.0", "--port", "8080"]

      ports {
        container_port = 8080
      }

      dynamic "env" {
        for_each = {
          AUTH_MODE            = "iap"
          IAP_AUDIENCE         = local.admin_audience
          STATIC_DIR           = "/app/frontend/dist/admin"
          DATA_DIR             = local.data_dir
          GCS_BUCKET           = google_storage_bucket.data.name
          WEEKLY_JOB           = local.job_path
          RUN_JOB              = local.run_job_path
          RUN_TIMEOUT_MINUTES  = tostring(var.run_timeout_minutes)
          GOOGLE_CLOUD_PROJECT = var.project_id
          RESTORE_ON_STARTUP   = "true"
        }
        content {
          name  = env.key
          value = env.value
        }
      }
      env {
        name = "DATABASE_URL"
        value_source {
          secret_key_ref {
            secret  = data.google_secret_manager_secret.database_url.secret_id
            version = "latest"
          }
        }
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "2Gi" # the warehouse, Parquet snapshot and indicator frames all live in memory
        }
        # Loads run in the run job; dbt and Data sync still work between requests, and a scheduled daily chain needs the
        # scheduler thread awake.
        cpu_idle          = false
        startup_cpu_boost = true
      }

      # Startup restores the warehouse from the snapshot before the API answers.
      startup_probe {
        period_seconds    = 10
        timeout_seconds   = 5
        failure_threshold = 24
        http_get {
          path = "/api/health"
        }
      }
    }
  }

  depends_on = [
    google_secret_manager_secret_iam_member.database_url,
    google_storage_bucket_iam_member.snapshot,
  ]
}

# -- The user app: each person's own data over a read-only copy of the warehouse ---------------------------------------------

resource "google_cloud_run_v2_service" "app" {
  name                = local.user_name
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL" # reachable, but IAP admits only signed-in, allowed Google accounts
  iap_enabled         = true
  deletion_protection = false

  template {
    service_account = data.google_service_account.app.email
    timeout         = "300s"

    scaling {
      min_instance_count = 0 # free when idle; a new instance restores the latest snapshot
      max_instance_count = 1
    }

    containers {
      image = var.image # the image's default command: uvicorn app.user_api.main:app

      ports {
        container_port = 8080
      }

      dynamic "env" {
        for_each = {
          AUTH_MODE          = "iap"
          IAP_AUDIENCE       = local.user_audience
          STATIC_DIR         = "/app/frontend/dist/user"
          DATA_DIR           = local.data_dir
          GCS_BUCKET         = google_storage_bucket.data.name
          RESTORE_ON_STARTUP = "true"
        }
        content {
          name  = env.key
          value = env.value
        }
      }
      env {
        name = "DATABASE_URL"
        value_source {
          secret_key_ref {
            secret  = data.google_secret_manager_secret.database_url.secret_id
            version = "latest"
          }
        }
      }
      dynamic "env" {
        for_each = local.email ? [var.gmail_user] : []
        content {
          name  = "GMAIL_USER"
          value = env.value
        }
      }
      dynamic "env" {
        for_each = local.secret_env
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = env.value
              version = "latest"
            }
          }
        }
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "2Gi" # its own copy of the warehouse lives in memory too
        }
        cpu_idle          = true # no background work: everything happens inside a request
        startup_cpu_boost = true
      }

      startup_probe {
        period_seconds    = 10
        timeout_seconds   = 5
        failure_threshold = 24
        http_get {
          path = "/api/health"
        }
      }
    }
  }

  depends_on = [
    google_secret_manager_secret_iam_member.database_url,
    google_secret_manager_secret_iam_member.gmail_password,
    google_secret_manager_secret_iam_member.telegram_token,
    google_storage_bucket_iam_member.snapshot_reader,
  ]
}

# -- Who may open each app -------------------------------------------------------------------------------------------------

# IAP checks the visitor's Google account, then calls the service as its own service agent. Nobody else may invoke them.
resource "google_cloud_run_v2_service_iam_member" "iap_invoker" {
  for_each = { admin = google_cloud_run_v2_service.admin, app = google_cloud_run_v2_service.app }
  name     = each.value.name
  location = each.value.location
  role     = "roles/run.invoker"
  member   = "serviceAccount:service-${data.google_project.this.number}@gcp-sa-iap.iam.gserviceaccount.com"
}

# Authoritative: anyone not in a list loses access on the next apply.
resource "google_iap_web_cloud_run_service_iam_binding" "admins" {
  cloud_run_service_name = google_cloud_run_v2_service.admin.name
  location               = google_cloud_run_v2_service.admin.location
  role                   = "roles/iap.httpsResourceAccessor"
  members                = local.admin_members
}

resource "google_iap_web_cloud_run_service_iam_binding" "users" {
  cloud_run_service_name = google_cloud_run_v2_service.app.name
  location               = google_cloud_run_v2_service.app.location
  role                   = "roles/iap.httpsResourceAccessor"
  members                = local.web_members
}

# -- The weekly load ---------------------------------------------------------------------------------------------------------

resource "google_cloud_run_v2_job" "weekly" {
  name                = local.job_name
  location            = var.region
  deletion_protection = false

  template {
    task_count = 1

    template {
      service_account = data.google_service_account.weekly.email
      timeout         = "5400s"
      max_retries     = 0 # a retry would load on top of a half-finished run; the Recover button reruns on purpose


      containers {
        image   = var.image
        command = ["/app/deploy/weekly.sh"]

        env {
          name  = "DATA_DIR"
          value = local.data_dir
        }
        env {
          name  = "GCS_BUCKET"
          value = google_storage_bucket.data.name
        }
        env {
          name  = "SOURCES"
          value = "both"
        }
        env {
          name  = "GOOGLE_CLOUD_PROJECT" # links from each run to its logs
          value = var.project_id
        }
        env {
          name  = "APP_URL" # links in the weekly summary and alert emails, to the user app
          value = google_cloud_run_v2_service.app.uri
        }
        dynamic "env" {
          for_each = local.email ? [var.gmail_user] : []
          content {
            name  = "GMAIL_USER"
            value = env.value
          }
        }
        dynamic "env" {
          for_each = local.secret_env
          content {
            name = env.key
            value_source {
              secret_key_ref {
                secret  = env.value
                version = "latest"
              }
            }
          }
        }
        env {
          name = "DATABASE_URL"
          value_source {
            secret_key_ref {
              secret  = data.google_secret_manager_secret.database_url.secret_id
              version = "latest"
            }
          }
        }

        resources {
          limits = {
            cpu    = "2"
            memory = "4Gi"
          }
        }
      }
    }
  }

  depends_on = [
    google_secret_manager_secret_iam_member.database_url,
    google_secret_manager_secret_iam_member.gmail_password,
    google_secret_manager_secret_iam_member.telegram_token,
    google_storage_bucket_iam_member.snapshot,
  ]
}

# -- Loads started from the admin app ----------------------------------------------------------------------------------------

# One execution per load: Google stops it at the timeout, and the admin app scaling to zero can't cut it short. It restores
# the snapshot, runs, and publishes the snapshot again. Same identity as the weekly job: the app database and the bucket.
resource "google_cloud_run_v2_job" "run" {
  name                = local.run_job_name
  location            = var.region
  deletion_protection = false

  template {
    task_count = 1

    template {
      service_account = data.google_service_account.weekly.email
      timeout         = "${var.run_timeout_minutes * 60}s"
      max_retries     = 0 # a retry would load on top of a half-finished run; Run again on purpose

      containers {
        image   = var.image
        command = ["/app/deploy/run.sh"]

        dynamic "env" {
          for_each = {
            DATA_DIR             = local.data_dir
            GCS_BUCKET           = google_storage_bucket.data.name
            RUN_TIMEOUT_MINUTES  = tostring(var.run_timeout_minutes)
            GOOGLE_CLOUD_PROJECT = var.project_id
          }
          content {
            name  = env.key
            value = env.value
          }
        }
        env {
          name = "DATABASE_URL"
          value_source {
            secret_key_ref {
              secret  = data.google_secret_manager_secret.database_url.secret_id
              version = "latest"
            }
          }
        }

        resources {
          limits = {
            cpu    = "2"
            memory = "4Gi"
          }
        }
      }
    }
  }

  depends_on = [
    google_secret_manager_secret_iam_member.database_url,
    google_storage_bucket_iam_member.snapshot,
  ]
}

resource "google_cloud_scheduler_job" "weekly" {
  name      = "openbyma-weekly"
  region    = var.region
  schedule  = var.weekly_schedule
  time_zone = "America/Argentina/Buenos_Aires"

  http_target {
    http_method = "POST"
    uri         = "https://run.googleapis.com/v2/${local.job_path}:run"

    oauth_token {
      service_account_email = data.google_service_account.scheduler.email
      scope                 = "https://www.googleapis.com/auth/cloud-platform"
    }
  }

  depends_on = [google_cloud_run_v2_job_iam_member.scheduler_runs_weekly]
}
