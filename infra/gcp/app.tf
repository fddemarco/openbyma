# The two apps (Cloud Run services, each behind IAP), the weekly load (Cloud Run job + Cloud Scheduler) and who may do
# what. The admin app (loads, dbt, the snapshot, the CEDEAR mapping) and the user app (each person's holdings, alerts
# and strategies) run as different service accounts, behind different allow-lists, from different entry points.

# -- Identities: one per workload, each with only what it uses ---------------------------------------------------------------

resource "google_service_account" "admin" {
  account_id   = "openbyma-admin"
  display_name = "OpenBYMA admin app on Cloud Run"
  depends_on   = [google_project_service.this]
}

resource "google_service_account" "app" {
  account_id   = "openbyma-app"
  display_name = "OpenBYMA user app on Cloud Run"
  depends_on   = [google_project_service.this]
}

resource "google_service_account" "weekly" {
  account_id   = "openbyma-weekly"
  display_name = "OpenBYMA weekly load (Cloud Run job)"
  depends_on   = [google_project_service.this]
}

resource "google_service_account" "scheduler" {
  account_id   = "openbyma-scheduler"
  display_name = "OpenBYMA scheduler: starts the weekly job"
  depends_on   = [google_project_service.this]
}

locals {
  # Read the app database: both apps and the job.
  database_readers = {
    admin  = google_service_account.admin
    app    = google_service_account.app
    weekly = google_service_account.weekly
  }
  # Replace the snapshot: the admin app (Data sync) and the job. The user app only restores it.
  snapshot_writers = {
    admin  = google_service_account.admin
    weekly = google_service_account.weekly
  }
  # Send alerts and summaries: the user app (Send now, Check now) and the job.
  senders = {
    app    = google_service_account.app
    weekly = google_service_account.weekly
  }
  run_as = {
    admin     = google_service_account.admin
    app       = google_service_account.app
    weekly    = google_service_account.weekly
    scheduler = google_service_account.scheduler
  }
  # The audience IAP signs into each app's JWT, which the app checks.
  admin_audience = "/projects/${data.google_project.this.number}/locations/${var.region}/services/${local.admin_name}"
  user_audience  = "/projects/${data.google_project.this.number}/locations/${var.region}/services/${local.user_name}"
}

# The deployer may deploy Cloud Run and Scheduler resources that run as these accounts, and no others (bootstrap.sh
# grants it no project-wide "act as").
resource "google_service_account_iam_member" "deployer_acts_as" {
  for_each           = local.run_as
  service_account_id = each.value.name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${var.deployer_service_account}"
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
  member = "serviceAccount:${google_service_account.app.email}"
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
  member   = "serviceAccount:${google_service_account.admin.email}"
}

resource "google_cloud_run_v2_job_iam_member" "scheduler_runs_weekly" {
  name     = google_cloud_run_v2_job.weekly.name
  location = google_cloud_run_v2_job.weekly.location
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.scheduler.email}"
}

# -- The admin app: loads, dbt, the snapshot, the CEDEAR mapping ---------------------------------------------------------------

resource "google_cloud_run_v2_service" "admin" {
  name                = local.admin_name
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL" # reachable, but IAP admits only signed-in admins
  iap_enabled         = true
  deletion_protection = false

  template {
    service_account = google_service_account.admin.email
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
          AUTH_MODE          = "iap"
          IAP_AUDIENCE       = local.admin_audience
          STATIC_DIR         = "/app/frontend/dist/admin"
          DATA_DIR           = local.data_dir
          GCS_BUCKET         = google_storage_bucket.data.name
          WEEKLY_JOB         = local.job_path
          RESTORE_ON_STARTUP = "true"
        }
        content {
          name  = env.key
          value = env.value
        }
      }
      env {
        name  = "ADMIN_EMAILS" # checked again by the app, behind IAP's own allow-list
        value = var.admin_emails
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
        # Pipelines started from the UI run as background tasks after the response; they need CPU between requests.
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
    google_service_account_iam_member.deployer_acts_as,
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
    service_account = google_service_account.app.email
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
        for_each = var.owner_email != "" ? [var.owner_email] : []
        content {
          name  = "OWNER_EMAIL" # gets the data saved before the app had users
          value = env.value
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
    google_service_account_iam_member.deployer_acts_as,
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
      service_account = google_service_account.weekly.email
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
    google_service_account_iam_member.deployer_acts_as,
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
      service_account_email = google_service_account.scheduler.email
      scope                 = "https://www.googleapis.com/auth/cloud-platform"
    }
  }

  depends_on = [google_cloud_run_v2_job_iam_member.scheduler_runs_weekly]
}
