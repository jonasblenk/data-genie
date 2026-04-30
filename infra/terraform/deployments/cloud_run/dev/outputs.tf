output "artifact_registry_repository" {
  value = google_artifact_registry_repository.containers.repository_id
}

output "raw_documents_bucket" {
  value = google_storage_bucket.raw_documents.name
}

output "parsed_documents_bucket" {
  value = google_storage_bucket.parsed_documents.name
}

output "web_service_url" {
  value = module.web_service.uri
}

output "api_service_url" {
  value = module.api_service.uri
}

output "worker_service_url" {
  value = module.worker_service.uri
}

output "worker_scheduler_job_name" {
  value = google_cloud_scheduler_job.worker_sync_drain.name
}
