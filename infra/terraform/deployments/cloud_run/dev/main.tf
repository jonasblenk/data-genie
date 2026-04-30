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
    "cloudscheduler.googleapis.com",
    "redis.googleapis.com",
    "run.googleapis.com",
    "secretmanager.googleapis.com",
    "sqladmin.googleapis.com",
    "storage.googleapis.com",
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

resource "google_service_account" "worker" {
  account_id   = "${var.environment}-data-genie-worker"
  display_name = "Data Genie Worker (${var.environment})"
}

resource "google_service_account" "scheduler" {
  account_id   = "${var.environment}-data-genie-scheduler"
  display_name = "Data Genie Scheduler (${var.environment})"
}

resource "random_password" "worker_drain_shared_secret" {
  length  = 40
  special = false
}

resource "google_artifact_registry_repository" "containers" {
  repository_id = local.artifact_repository
  location      = var.region
  format        = "DOCKER"
  description   = "Container images for Data Genie."

  depends_on = [google_project_service.required]
}

resource "google_storage_bucket" "raw_documents" {
  name                        = "${var.project_id}-${var.environment}-data-genie-raw"
  location                    = var.region
  uniform_bucket_level_access = true
  force_destroy               = false
  labels                      = local.labels

  depends_on = [google_project_service.required]
}

resource "google_storage_bucket" "parsed_documents" {
  name                        = "${var.project_id}-${var.environment}-data-genie-parsed"
  location                    = var.region
  uniform_bucket_level_access = true
  force_destroy               = false
  labels                      = local.labels

  depends_on = [google_project_service.required]
}

resource "google_secret_manager_secret" "worker_drain_shared_secret" {
  secret_id = "${local.name_prefix}-worker-drain-shared-secret"

  replication {
    auto {}
  }

  depends_on = [google_project_service.required]
}

resource "google_secret_manager_secret_version" "worker_drain_shared_secret" {
  secret      = google_secret_manager_secret.worker_drain_shared_secret.id
  secret_data = random_password.worker_drain_shared_secret.result
}

resource "google_secret_manager_secret_iam_member" "worker_drain_shared_secret_accessor" {
  secret_id = google_secret_manager_secret.worker_drain_shared_secret.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.worker.email}"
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
    APP_ENV                = var.environment
    GCP_PROJECT_ID         = var.project_id
    RAW_DOCUMENT_BUCKET    = google_storage_bucket.raw_documents.name
    PARSED_DOCUMENT_BUCKET = google_storage_bucket.parsed_documents.name
  }
}

module "worker_service" {
  source                = "../../../modules/cloud_run_service"
  service_name          = "${local.name_prefix}-worker"
  region                = var.region
  image                 = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.containers.repository_id}/${local.app_name}-worker:${var.image_tag}"
  service_account_email = google_service_account.worker.email
  labels                = local.labels
  command               = ["uvicorn"]
  args                  = ["app.server:app", "--host", "0.0.0.0", "--port", "8080"]
  invoker_members       = ["serviceAccount:${google_service_account.scheduler.email}"]
  env_vars = {
    DATA_GENIE_APP_ENV                      = var.environment
    DATA_GENIE_RAW_DOCUMENTS_BUCKET_NAME    = google_storage_bucket.raw_documents.name
    DATA_GENIE_PARSED_DOCUMENTS_BUCKET_NAME = google_storage_bucket.parsed_documents.name
  }
  secret_env_vars = {
    DATA_GENIE_WORKER_DRAIN_SHARED_SECRET = {
      secret_name = google_secret_manager_secret.worker_drain_shared_secret.secret_id
    }
  }
}

resource "google_cloud_scheduler_job" "worker_sync_drain" {
  name        = "${local.name_prefix}-worker-sync-drain"
  description = "Triggers bounded worker sync queue drains."
  schedule    = var.worker_scheduler_schedule
  time_zone   = "Etc/UTC"
  region      = var.region

  http_target {
    http_method = "POST"
    uri         = "${module.worker_service.uri}/internal/sync/drain"
    headers = {
      "Content-Type"              = "application/json"
      "X-Data-Genie-Worker-Token" = random_password.worker_drain_shared_secret.result
    }
    body = base64encode(jsonencode({ max_runs = var.worker_scheduler_max_runs }))

    oidc_token {
      service_account_email = google_service_account.scheduler.email
      audience              = module.worker_service.uri
    }
  }

  depends_on = [google_project_service.required]
}
