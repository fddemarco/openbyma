# Offline plan check, no GCP access needed: terraform init -backend=false && terraform test
mock_provider "google" {
  mock_data "google_project" {
    defaults = {
      number = "123456789012"
    }
  }
  mock_data "google_secret_manager_secret" {
    defaults = {
      id = "projects/openbyma-test/secrets/mocked"
    }
  }
}


variables {
  project_id      = "openbyma-test"
  billing_account = "000000-000000-000000"
  image           = "us-east1-docker.pkg.dev/openbyma-test/openbyma/app:abc123"
  user_access     = "me@example.com, group:friends@example.com"
  admin_access    = "group:openbyma-admins@example.com"
}

run "apps_are_private_and_behind_iap" {
  command = plan

  assert {
    condition     = alltrue([for app in [google_cloud_run_v2_service.app, google_cloud_run_v2_service.admin] : app.iap_enabled && app.invoker_iam_disabled != true])
    error_message = "Both apps must sit behind IAP, never open to everyone."
  }

  assert {
    condition     = nonsensitive(google_iap_web_cloud_run_service_iam_binding.users.members) == toset(["user:me@example.com", "group:friends@example.com"])
    error_message = "Exactly the allowed accounts and groups may open the user app; a bare email is a user."
  }

  assert {
    condition     = nonsensitive(google_iap_web_cloud_run_service_iam_binding.admins.members) == toset(["group:openbyma-admins@example.com"])
    error_message = "Exactly the admin group may open the admin app."
  }

  assert {
    condition     = alltrue([for m in google_cloud_run_v2_service_iam_member.iap_invoker : m.member == "serviceAccount:service-123456789012@gcp-sa-iap.iam.gserviceaccount.com"]) && length(google_cloud_run_v2_service_iam_member.iap_invoker) == 2
    error_message = "Only the IAP service agent may invoke the apps."
  }

  assert {
    condition     = google_cloud_run_v2_service.admin.template[0].scaling[0].max_instance_count == 1
    error_message = "One admin instance only: DuckDB has a single writer and the warehouse lives in memory."
  }
}

run "apps_are_separate" {
  command = plan

  assert {
    condition     = google_cloud_run_v2_service.admin.template[0].containers[0].args[0] == "app.admin_api.main:app" && try(length(google_cloud_run_v2_service.app.template[0].containers[0].args), 0) == 0
    error_message = "The admin service runs the admin app; the user service runs the image's default, the user app."
  }

  assert {
    condition     = data.google_service_account.admin.account_id != data.google_service_account.app.account_id
    error_message = "The two apps run as different service accounts."
  }

  assert {
    condition     = one([for e in google_cloud_run_v2_service.admin.template[0].containers[0].env : e.value if e.name == "IAP_AUDIENCE"]) == "/projects/123456789012/locations/us-east1/services/openbyma-admin" && one([for e in google_cloud_run_v2_service.app.template[0].containers[0].env : e.value if e.name == "IAP_AUDIENCE"]) == "/projects/123456789012/locations/us-east1/services/openbyma"
    error_message = "Each app checks IAP's JWT for its own service only."
  }

  assert {
    condition     = alltrue([for app in [google_cloud_run_v2_service.app, google_cloud_run_v2_service.admin] : one([for e in app.template[0].containers[0].env : e.value if e.name == "AUTH_MODE"]) == "iap"])
    error_message = "Deployed apps identify callers by IAP's signed header, never as the local user."
  }

  assert {
    condition     = length([for e in google_cloud_run_v2_service.app.template[0].containers[0].env : e if e.name == "WEEKLY_JOB"]) == 0
    error_message = "Only the admin app knows the weekly job."
  }

  assert {
    condition     = length([for app in [google_cloud_run_v2_service.app, google_cloud_run_v2_service.admin] : app if length([for e in app.template[0].containers[0].env : e if contains(["ADMIN_EMAILS", "OWNER_EMAIL"], e.name)]) > 0]) == 0
    error_message = "Who is an admin lives in IAM only, not in the apps' settings."
  }
}

run "data_stays_private" {
  command = plan



  assert {
    condition     = google_storage_bucket.data.public_access_prevention == "enforced" && google_storage_bucket.data.uniform_bucket_level_access && google_storage_bucket.data.versioning[0].enabled
    error_message = "The snapshot bucket must be private, uniformly controlled and versioned."
  }

  assert {
    condition     = nonsensitive(alltrue([for app in [google_cloud_run_v2_service.app, google_cloud_run_v2_service.admin] : one([for e in app.template[0].containers[0].env : e.value_source[0].secret_key_ref[0].secret if e.name == "DATABASE_URL"]) == "openbyma-database-url"]) && one([for e in google_cloud_run_v2_job.weekly.template[0].template[0].containers[0].env : e.value_source[0].secret_key_ref[0].secret if e.name == "DATABASE_URL"]) == "openbyma-database-url")
    error_message = "The apps and the job read DATABASE_URL from the Neon secret, never from a plain value."
  }

  assert {
    condition     = length(google_secret_manager_secret_iam_member.database_url) == 3 && toset([for m in google_secret_manager_secret_iam_member.database_url : m.role]) == toset(["roles/secretmanager.secretAccessor"])
    error_message = "Only the two apps and the weekly job may read the database URL."
  }

  assert {
    condition     = google_artifact_registry_repository.app.docker_config[0].immutable_tags
    error_message = "Image tags must be immutable."
  }
}

run "least_privilege" {
  command = plan

  # Pin the looked-up account's email so the scheduler check has a known value.
  override_data {
    target = data.google_service_account.scheduler
    values = {
      email = "openbyma-scheduler@openbyma-test.iam.gserviceaccount.com"
      name  = "projects/openbyma-test/serviceAccounts/openbyma-scheduler@openbyma-test.iam.gserviceaccount.com"
    }
  }

  assert {
    condition     = toset([for m in google_storage_bucket_iam_member.snapshot : m.role]) == toset(["roles/storage.objectUser"]) && toset(keys(google_storage_bucket_iam_member.snapshot)) == toset(["admin", "weekly"])
    error_message = "Only the admin app and the weekly job may replace the snapshot."
  }

  assert {
    condition     = google_storage_bucket_iam_member.snapshot_reader.role == "roles/storage.objectViewer"
    error_message = "The user app may only read the snapshot."
  }

  assert {
    condition     = google_cloud_run_v2_job_iam_member.admin_runs_weekly.role == "roles/run.jobsExecutorWithOverrides" && google_cloud_run_v2_job_iam_member.scheduler_runs_weekly.role == "roles/run.invoker"
    error_message = "The admin app starts the job with overrides; the scheduler only starts it; the user app can't."
  }

  assert {
    condition     = google_cloud_scheduler_job.weekly.http_target[0].oauth_token[0].service_account_email == "openbyma-scheduler@openbyma-test.iam.gserviceaccount.com" && google_cloud_scheduler_job.weekly.time_zone == "America/Argentina/Buenos_Aires"
    error_message = "The scheduler starts the job as its own account, on Buenos Aires time."
  }
}

run "email_and_telegram_are_off_by_default" {
  command = plan

  assert {
    condition     = length(google_secret_manager_secret_iam_member.gmail_password) == 0 && length([for e in google_cloud_run_v2_job.weekly.template[0].template[0].containers[0].env : e if startswith(e.name, "GMAIL")]) == 0 && length([for e in google_cloud_run_v2_service.app.template[0].containers[0].env : e if startswith(e.name, "GMAIL") || startswith(e.name, "TELEGRAM")]) == 0
    error_message = "Without gmail_user or telegram_token_secret the app and the job get no sender settings."
  }

  assert {
    condition     = length(google_secret_manager_secret_iam_member.telegram_token) == 0
    error_message = "Without telegram_token_secret nobody reads a Telegram token."
  }
}

run "summary_email_reads_the_password_from_secret_manager" {
  command = plan

  override_resource {
    target          = google_cloud_run_v2_service.app
    override_during = plan
    values = {
      uri = "https://openbyma-test.a.run.app"
    }
  }

  variables {
    gmail_user            = "me@gmail.com"
    telegram_token_secret = "openbyma-telegram-bot-token"
  }

  assert {
    condition     = one([for e in google_cloud_run_v2_job.weekly.template[0].template[0].containers[0].env : e.value_source[0].secret_key_ref[0].secret if e.name == "GMAIL_APP_PASSWORD"]) == "openbyma-gmail-app-password"
    error_message = "The Gmail app password must come from Secret Manager."
  }

  assert {
    condition     = one([for e in google_cloud_run_v2_job.weekly.template[0].template[0].containers[0].env : e.value if e.name == "APP_URL"]) == "https://openbyma-test.a.run.app"
    error_message = "The summary email links to the deployed app."
  }

  assert {
    condition     = one([for e in google_cloud_run_v2_service.app.template[0].containers[0].env : e.value_source[0].secret_key_ref[0].secret if e.name == "TELEGRAM_BOT_TOKEN"]) == "openbyma-telegram-bot-token"
    error_message = "The Telegram bot token must come from Secret Manager."
  }

  assert {
    condition     = toset(keys(google_secret_manager_secret_iam_member.gmail_password)) == toset(["app", "weekly"]) && toset(keys(google_secret_manager_secret_iam_member.telegram_token)) == toset(["app", "weekly"])
    error_message = "Only the user app and the weekly job may read the senders' secrets; the admin app sends nothing."
  }
}

run "requires_someone_with_user_access" {
  command = plan

  variables {
    user_access = " , "
  }

  expect_failures = [var.user_access]
}

run "requires_an_admin" {
  command = plan

  variables {
    admin_access = ""
  }

  expect_failures = [var.admin_access]
}

run "rejects_an_unknown_member_kind" {
  command = plan

  variables {
    admin_access = "serviceAccount:robot@example.iam.gserviceaccount.com"
  }

  expect_failures = [var.admin_access]
}

run "loads_run_in_a_job_with_a_timeout" {
  command = plan

  assert {
    condition     = google_cloud_run_v2_job.run.template[0].template[0].timeout == "1800s" && google_cloud_run_v2_job.run.template[0].template[0].max_retries == 0
    error_message = "Each load runs once, and Google stops it after 30 minutes by default."
  }

  assert {
    condition     = one([for e in google_cloud_run_v2_service.admin.template[0].containers[0].env : e.value if e.name == "RUN_JOB"]) == "projects/openbyma-test/locations/us-east1/jobs/openbyma-run" && one([for e in google_cloud_run_v2_service.admin.template[0].containers[0].env : e.value if e.name == "RUN_TIMEOUT_MINUTES"]) == "30"
    error_message = "The admin app starts loads in the run job, and knows its timeout."
  }

  assert {
    condition     = one([for e in google_cloud_run_v2_job.run.template[0].template[0].containers[0].env : e.value if e.name == "RUN_TIMEOUT_MINUTES"]) == "30" && one([for e in google_cloud_run_v2_job.run.template[0].template[0].containers[0].env : e.value_source[0].secret_key_ref[0].secret if e.name == "DATABASE_URL"]) == "openbyma-database-url"
    error_message = "The run job records runs in the app database and knows its own timeout."
  }

  assert {
    condition     = google_cloud_run_v2_job_iam_member.admin_runs_loads.role == "roles/run.jobsExecutorWithOverrides" && toset([for m in google_cloud_run_v2_job_iam_member.admin_watches_jobs : m.role]) == toset(["roles/run.viewer"]) && toset(keys(google_cloud_run_v2_job_iam_member.admin_watches_jobs)) == toset(["weekly", "run"])
    error_message = "The admin app starts the run job and sees both jobs' executions (one load at a time)."
  }

  assert {
    condition     = length([for e in google_cloud_run_v2_job.run.template[0].template[0].containers[0].env : e if startswith(e.name, "GMAIL") || startswith(e.name, "TELEGRAM")]) == 0
    error_message = "The run job sends nothing."
  }
}

run "run_timeout_is_a_variable" {
  command = plan

  variables {
    run_timeout_minutes = 90
  }

  assert {
    condition     = google_cloud_run_v2_job.run.template[0].template[0].timeout == "5400s"
    error_message = "run_timeout_minutes sets the run job's timeout."
  }
}

run "rejects_a_fractional_run_timeout" {
  command = plan

  variables {
    run_timeout_minutes = 2.5
  }

  expect_failures = [var.run_timeout_minutes]
}
