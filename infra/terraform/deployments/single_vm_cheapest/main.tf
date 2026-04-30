locals {
  app_name            = "data-genie"
  name_prefix         = "${local.app_name}-${var.environment}"
  artifact_repository = "${local.app_name}-${var.environment}"
  labels = {
    application = local.app_name
    environment = var.environment
    managed_by  = "terraform"
    deployment  = "single-vm-cheapest"
  }
  required_apis = [
    "artifactregistry.googleapis.com",
    "compute.googleapis.com",
    "secretmanager.googleapis.com",
  ]
  registry_host = "${var.region}-docker.pkg.dev"
}

resource "google_project_service" "required" {
  for_each           = toset(local.required_apis)
  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

resource "google_service_account" "vm" {
  account_id   = "${var.environment}-data-genie-vm"
  display_name = "Data Genie VM (${var.environment})"
}

resource "google_project_iam_member" "vm_artifact_registry_reader" {
  project = var.project_id
  role    = "roles/artifactregistry.reader"
  member  = "serviceAccount:${google_service_account.vm.email}"
}

resource "google_project_iam_member" "vm_secret_manager_accessor" {
  project = var.project_id
  role    = "roles/secretmanager.secretAccessor"
  member  = "serviceAccount:${google_service_account.vm.email}"
}

resource "google_compute_address" "app" {
  name   = "${local.name_prefix}-ip"
  region = var.region
}

resource "google_compute_disk" "postgres_data" {
  name = "${local.name_prefix}-postgres-data"
  zone = var.zone
  type = var.boot_disk_type
  size = var.postgres_disk_size_gb
}

resource "random_password" "postgres_password" {
  length  = 24
  special = false
}

resource "random_password" "worker_drain_shared_secret" {
  length  = 40
  special = false
}

locals {
  docker_compose = templatefile("${path.module}/templates/docker-compose.yaml.tftpl", {
    environment                  = var.environment
    web_image                    = "${local.registry_host}/${var.project_id}/${local.artifact_repository}/${local.app_name}-web:${var.image_tag}"
    api_image                    = "${local.registry_host}/${var.project_id}/${local.artifact_repository}/${local.app_name}-api:${var.image_tag}"
    worker_image                 = "${local.registry_host}/${var.project_id}/${local.artifact_repository}/${local.app_name}-worker:${var.image_tag}"
    db_name                      = "data_genie"
    db_user                      = "postgres"
    db_password                  = random_password.postgres_password.result
    auth_mode                    = var.auth_mode
    worker_drain_shared_secret   = random_password.worker_drain_shared_secret.result
    worker_poll_interval_seconds = var.worker_poll_interval_seconds
  })
  caddyfile = <<-EOT
    data-genie.example.com {
      encode gzip

      handle /api/* {
        reverse_proxy api:8080
      }

      handle {
        reverse_proxy web:8080
      }
    }
  EOT
  startup_script = templatefile("${path.module}/templates/startup.sh.tftpl", {
    artifact_registry_host = local.registry_host
    compose_content        = local.docker_compose
    caddyfile_content      = local.caddyfile
    secret_env_json        = jsonencode(var.secret_manager_env_vars)
    plain_env_json         = jsonencode(var.plain_env_vars)
  })
}

resource "google_compute_firewall" "web_http" {
  name    = "${local.name_prefix}-web-http"
  network = var.network

  allow {
    protocol = "tcp"
    ports    = ["80"]
  }

  source_ranges = var.web_source_ranges
  target_tags   = [local.name_prefix]
}

resource "google_compute_firewall" "web_https" {
  name    = "${local.name_prefix}-web-https"
  network = var.network

  allow {
    protocol = "tcp"
    ports    = ["443"]
  }

  source_ranges = var.web_source_ranges
  target_tags   = [local.name_prefix]
}

resource "google_compute_instance" "app" {
  name                      = "${local.name_prefix}-app"
  machine_type              = var.machine_type
  zone                      = var.zone
  allow_stopping_for_update = true
  tags                      = [local.name_prefix]
  labels                    = local.labels

  boot_disk {
    auto_delete = true

    initialize_params {
      image = "projects/debian-cloud/global/images/family/debian-12"
      size  = var.boot_disk_size_gb
      type  = var.boot_disk_type
    }
  }

  network_interface {
    network = var.network

    access_config {
      nat_ip = google_compute_address.app.address
    }
  }

  attached_disk {
    source      = google_compute_disk.postgres_data.id
    device_name = "postgres-data"
  }

  metadata_startup_script = local.startup_script

  service_account {
    email  = google_service_account.vm.email
    scopes = ["cloud-platform"]
  }

  depends_on = [
    google_project_service.required,
    google_project_iam_member.vm_artifact_registry_reader,
    google_project_iam_member.vm_secret_manager_accessor,
    google_compute_address.app,
    google_compute_disk.postgres_data,
  ]
}
