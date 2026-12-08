# Offline plan check, no GCP access needed: terraform init -backend=false && terraform test
mock_provider "google" {
  mock_data "google_project" {
    defaults = {
      number = "123456789012"
    }
  }
}

mock_provider "random" {}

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

  assert {
    condition     = google_cloud_run_v2_service.app.template[0].vpc_access[0].egress == "PRIVATE_RANGES_ONLY" && google_cloud_run_v2_job.weekly.template[0].template[0].vpc_access[0].egress == "PRIVATE_RANGES_ONLY"
    error_message = "The app and the job reach Cloud SQL over the VPC."
  }
}

run "data_stays_private" {
  command = plan

  assert {
    condition     = google_sql_database_instance.main.settings[0].ip_configuration[0].ipv4_enabled == false
    error_message = "Cloud SQL must not have a public IP."
  }

  assert {
    condition     = google_sql_database_instance.main.deletion_protection && google_sql_database_instance.main.settings[0].backup_configuration[0].enabled
    error_message = "The app database must be protected from deletion and backed up."
  }

  assert {
    condition     = google_storage_bucket.data.public_access_prevention == "enforced" && google_storage_bucket.data.uniform_bucket_level_access && google_storage_bucket.data.versioning[0].enabled
    error_message = "The snapshot bucket must be private, uniformly controlled and versioned."
  }

  assert {
    condition     = google_sql_user.app.password == null && google_secret_manager_secret_version.database_url.secret_data == null
    error_message = "The database password must only travel through write-only arguments."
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
