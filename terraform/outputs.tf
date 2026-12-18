output "cloud_run_service_uri" {
  description = "HTTPS URL of the deployed Nimbus Ops Agent Cloud Run service."
  value       = google_cloud_run_v2_service.nimbus_ops_agent.uri
}

output "runtime_service_account_email" {
  description = "Email of the least-privilege service account bound to the agent."
  value       = google_service_account.agent_runtime.email
}

output "staging_bucket_uri" {
  description = "GCS staging bucket URI for Vertex AI Agent Engine deployments."
  value       = "gs://${google_storage_bucket.staging_bucket.name}"
}

output "artifact_registry_repository" {
  description = "Artifact Registry repository path for built agent containers."
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.agent_images.repository_id}"
}
