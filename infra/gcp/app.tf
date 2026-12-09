# The app (Cloud Run service), the weekly load (Cloud Run job + Cloud Scheduler) and who may do what.

# -- Identities: one per workload, each with only what it uses ---------------------------------------------------------------

resource "google_service_account" "app" {
  account_id   = "openbyma-app"
  display_name = "OpenBYMA app on Cloud Run"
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
  workloads = {
    app    = google_service_account.app
    weekly = google_service_account.weekly
  }
  run_as = {
    app       = google_service_account.app
    weekly    = google_service_account.weekly
    scheduler = google_service_account.scheduler
  }
}

# The deployer may deploy Cloud Run and Scheduler resources that run as these accounts, and no others (bootstrap.sh
# grants it no project-wide "act as").
resource "google_service_account_iam_member" "deployer_acts_as" {
  for_each           = local.run_as
  service_account_id = each.value.name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${var.deployer_service_account}"
}

# Both the app (Data sync buttons) and the weekly job read and replace the snapshot.
resource "google_storage_bucket_iam_member" "snapshot" {
  for_each = local.workloads
  bucket   = google_storage_bucket.data.name
  role     = "roles/storage.objectUser"
  member   = "serviceAccount:${each.value.email}"
}

resource "google_secret_manager_secret_iam_member" "database_url" {
  for_each  = local.workloads
  secret_id = data.google_secret_manager_secret.database_url.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${each.value.email}"
}

# Only the weekly job sends the summary email.
resource "google_secret_manager_secret_iam_member" "gmail_password" {
  count     = local.email ? 1 : 0
  secret_id = data.google_secret_manager_secret.gmail_password[0].id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.weekly.email}"
}

# The app's Recover button starts the job with SOURCES / RECOVER_FROM / RECOVER_TO overrides.
resource "google_cloud_run_v2_job_iam_member" "app_runs_weekly" {
  name     = google_cloud_run_v2_job.weekly.name
  location = google_cloud_run_v2_job.weekly.location
  role     = "roles/run.jobsExecutorWithOverrides"
  member   = "serviceAccount:${google_service_account.app.email}"
}

resource "google_cloud_run_v2_job_iam_member" "scheduler_runs_weekly" {
  name     = google_cloud_run_v2_job.weekly.name
  location = google_cloud_run_v2_job.weekly.location
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.scheduler.email}"
}

# -- The app: API + UI behind IAP ------------------------------------------------------------------------------------------

resource "google_cloud_run_v2_service" "app" {
  name                = "openbyma"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL" # reachable, but IAP admits only signed-in, allowed Google accounts
  iap_enabled         = true
  deletion_protection = false

  template {
    service_account = google_service_account.app.email
    timeout         = "900s" # a pipeline or dbt run started from the UI

    scaling {
      min_instance_count = 0 # free when idle; the first page after a pause waits for the snapshot restore
      max_instance_count = 1 # one DuckDB writer, and the warehouse lives in the instance's memory
    }


    containers {
      image = var.image

      ports {
        container_port = 8080
      }

      env {
        name  = "DATA_DIR"
        value = local.data_dir
      }
      env {
        name  = "GCS_BUCKET"
        value = google_storage_bucket.data.name
      }
      env {
        name  = "WEEKLY_JOB"
        value = local.job_path
      }
      env {
        name  = "RESTORE_ON_STARTUP"
        value = "true"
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

# IAP checks the visitor's Google account, then calls the service as its own service agent.
resource "google_cloud_run_v2_service_iam_member" "iap_invoker" {
  name     = google_cloud_run_v2_service.app.name
  location = google_cloud_run_v2_service.app.location
  role     = "roles/run.invoker"
  member   = "serviceAccount:service-${data.google_project.this.number}@gcp-sa-iap.iam.gserviceaccount.com"
}

# Who may open the app. Authoritative: anyone not in the list loses access on the next apply.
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
          name  = "APP_URL" # links in the weekly summary email
          value = google_cloud_run_v2_service.app.uri
        }
        dynamic "env" {
          for_each = local.email ? { GMAIL_USER = var.gmail_user, SUMMARY_RECIPIENTS = var.summary_recipients } : {}
          content {
            name  = env.key
            value = env.value
          }
        }
        dynamic "env" {
          for_each = local.email ? [data.google_secret_manager_secret.gmail_password[0].secret_id] : []
          content {
            name = "GMAIL_APP_PASSWORD"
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
