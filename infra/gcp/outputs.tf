output "app_url" {
  description = "The user app (sign in with an allowed Google account)."
  value       = google_cloud_run_v2_service.app.uri
}

output "admin_url" {
  description = "The admin app (sign in with an admin's Google account)."
  value       = google_cloud_run_v2_service.admin.uri
}

output "image_repository" {
  description = "Where the infra workflow pushes app images."
  value       = "${google_artifact_registry_repository.app.location}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.app.repository_id}"
}

output "snapshot_bucket" {
  description = "The warehouse snapshot (GCS_BUCKET for a local `make pull-data`)."
  value       = google_storage_bucket.data.name
}

output "weekly_job" {
  description = "Start the weekly load now."
  value       = "gcloud run jobs execute ${google_cloud_run_v2_job.weekly.name} --region ${var.region} --project ${var.project_id}"
}
