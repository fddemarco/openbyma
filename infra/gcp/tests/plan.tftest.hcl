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
  project_id               = "openbyma-test"
  billing_account          = "000000-000000-000000"
  deployer_service_account = "terraform-deployer@openbyma-test.iam.gserviceaccount.com"
  image                    = "us-east1-docker.pkg.dev/openbyma-test/openbyma/app:abc123"
  web_allowed_emails       = "me@example.com, friend@example.com"
}

run "app_is_private_and_behind_iap" {
  command = plan

  assert {
    condition     = google_cloud_run_v2_service.app.iap_enabled && google_cloud_run_v2_service.app.invoker_iam_disabled != true
    error_message = "The app must sit behind IAP, never open to everyone."
  }

  assert {
    condition     = nonsensitive(google_iap_web_cloud_run_service_iam_binding.users.members) == toset(["user:me@example.com", "user:friend@example.com"])
    error_message = "Exactly the allowed emails may open the app."
  }

  assert {
    condition     = google_cloud_run_v2_service_iam_member.iap_invoker.member == "serviceAccount:service-123456789012@gcp-sa-iap.iam.gserviceaccount.com"
    error_message = "Only the IAP service agent may invoke the app."
  }

  assert {
    condition     = google_cloud_run_v2_service.app.template[0].scaling[0].max_instance_count == 1
    error_message = "One instance only: DuckDB has a single writer and the warehouse lives in memory."
  }

}

run "data_stays_private" {
  command = plan



  assert {
    condition     = google_storage_bucket.data.public_access_prevention == "enforced" && google_storage_bucket.data.uniform_bucket_level_access && google_storage_bucket.data.versioning[0].enabled
    error_message = "The snapshot bucket must be private, uniformly controlled and versioned."
  }

  assert {
    condition     = one([for e in google_cloud_run_v2_service.app.template[0].containers[0].env : e.value_source[0].secret_key_ref[0].secret if e.name == "DATABASE_URL"]) == "openbyma-database-url" && one([for e in google_cloud_run_v2_job.weekly.template[0].template[0].containers[0].env : e.value_source[0].secret_key_ref[0].secret if e.name == "DATABASE_URL"]) == "openbyma-database-url"
    error_message = "The app and the job read DATABASE_URL from the Neon secret, never from a plain value."
  }

  assert {
    condition     = length(google_secret_manager_secret_iam_member.database_url) == 2 && toset([for m in google_secret_manager_secret_iam_member.database_url : m.role]) == toset(["roles/secretmanager.secretAccessor"])
    error_message = "Only the app and the weekly job may read the database URL."
  }

  assert {
    condition     = google_artifact_registry_repository.app.docker_config[0].immutable_tags
    error_message = "Image tags must be immutable."
  }
}

run "least_privilege" {
  command = plan

  # The account's email is only known after apply; pin it so the scheduler check can run on a plan.
  override_resource {
    target          = google_service_account.scheduler
    override_during = plan
    values = {
      email = "openbyma-scheduler@openbyma-test.iam.gserviceaccount.com"
      name  = "projects/openbyma-test/serviceAccounts/openbyma-scheduler@openbyma-test.iam.gserviceaccount.com"
    }
  }

  assert {
    condition     = toset([for m in google_storage_bucket_iam_member.snapshot : m.role]) == toset(["roles/storage.objectUser"]) && length(google_storage_bucket_iam_member.snapshot) == 2
    error_message = "Only the app and the weekly job may use the snapshot bucket, as object users."
  }

  assert {
    condition     = length(google_service_account_iam_member.deployer_acts_as) == 3 && alltrue([for m in google_service_account_iam_member.deployer_acts_as : m.member == "serviceAccount:terraform-deployer@openbyma-test.iam.gserviceaccount.com"])
    error_message = "The deployer may act as the three app service accounts only."
  }

  assert {
    condition     = google_cloud_run_v2_job_iam_member.app_runs_weekly.role == "roles/run.jobsExecutorWithOverrides" && google_cloud_run_v2_job_iam_member.scheduler_runs_weekly.role == "roles/run.invoker"
    error_message = "The app starts the job with overrides; the scheduler only starts it."
  }

  assert {
    condition     = google_cloud_scheduler_job.weekly.http_target[0].oauth_token[0].service_account_email == "openbyma-scheduler@openbyma-test.iam.gserviceaccount.com" && google_cloud_scheduler_job.weekly.time_zone == "America/Argentina/Buenos_Aires"
    error_message = "The scheduler starts the job as its own account, on Buenos Aires time."
  }
}

run "summary_email_is_off_by_default" {
  command = plan

  assert {
    condition     = length(google_secret_manager_secret_iam_member.gmail_password) == 0 && length([for e in google_cloud_run_v2_job.weekly.template[0].template[0].containers[0].env : e if startswith(e.name, "GMAIL")]) == 0
    error_message = "Without gmail_user the job gets no Gmail settings."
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
    gmail_user         = "me@gmail.com"
    summary_recipients = "me@gmail.com,friend@example.com"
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
    condition     = length(google_secret_manager_secret_iam_member.gmail_password) == 1
    error_message = "Only the weekly job may read the Gmail password."
  }
}

run "requires_an_allowed_email" {
  command = plan

  variables {
    web_allowed_emails = " , "
  }

  expect_failures = [var.web_allowed_emails]
}

run "requires_a_service_account_deployer" {
  command = plan

  variables {
    deployer_service_account = "me@gmail.com"
  }

  expect_failures = [var.deployer_service_account]
}
