output "artifact_registry_repository" {
  value = google_artifact_registry_repository.containers.repository_id
}



output "web_service_url" {
  value = module.web_service.uri
}

output "api_service_url" {
  value = module.api_service.uri
}
