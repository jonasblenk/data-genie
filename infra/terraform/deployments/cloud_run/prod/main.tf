locals {
  app_name            = "data-genie"
  name_prefix         = "${local.app_name}-${var.environment}"
  artifact_repository = "${local.app_name}-${var.environment}"
  labels = {
    application = local.app_name
    environment = var.environment
    managed_by  = "terraform"
  }
  required_apis = [
    "artifactregistry.googleapis.com",
    "cloudbuild.googleapis.com",
    "run.googleapis.com",
    "secretmanager.googleapis.com",
    "sqladmin.googleapis.com",
  ]
}

resource "google_project_service" "required" {
  for_each           = toset(local.required_apis)
  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

resource "google_service_account" "web" {
  account_id   = "${var.environment}-data-genie-web"
  display_name = "Data Genie Web (${var.environment})"
}

resource "google_service_account" "api" {
  account_id   = "${var.environment}-data-genie-api"
  display_name = "Data Genie API (${var.environment})"
}




resource "google_artifact_registry_repository" "containers" {
  repository_id = local.artifact_repository
  location      = var.region
  format        = "DOCKER"
  description   = "Container images for Data Genie."

  depends_on = [google_project_service.required]
}






module "web_service" {
  source                = "../../../modules/cloud_run_service"
  service_name          = "${local.name_prefix}-web"
  region                = var.region
  image                 = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.containers.repository_id}/${local.app_name}-web:${var.image_tag}"
  service_account_email = google_service_account.web.email
  allow_unauthenticated = true
  labels                = local.labels
  env_vars = {
    APP_ENV           = var.environment
    VITE_API_BASE_URL = module.api_service.uri
  }
}

module "api_service" {
  source                = "../../../modules/cloud_run_service"
  service_name          = "${local.name_prefix}-api"
  region                = var.region
  image                 = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.containers.repository_id}/${local.app_name}-api:${var.image_tag}"
  service_account_email = google_service_account.api.email
  labels                = local.labels
  env_vars = {
    APP_ENV        = var.environment
    GCP_PROJECT_ID = var.project_id
  }
}
