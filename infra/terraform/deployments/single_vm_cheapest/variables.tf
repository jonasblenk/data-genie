variable "project_id" {
  description = "GCP project ID."
  type        = string
}

variable "region" {
  description = "Primary deployment region."
  type        = string
  default     = "europe-west1"
}

variable "zone" {
  description = "Primary deployment zone."
  type        = string
  default     = "europe-west1-b"
}

variable "environment" {
  description = "Single environment label."
  type        = string
  default     = "single"
}

variable "image_tag" {
  description = "Container image tag to deploy."
  type        = string
  default     = "latest"
}

variable "machine_type" {
  description = "Compute Engine machine type for the cheapest deployment."
  type        = string
  default     = "e2-small"
}

variable "boot_disk_size_gb" {
  description = "Boot disk size in GB."
  type        = number
  default     = 5
}

variable "postgres_disk_size_gb" {
  description = "Persistent disk size in GB for Postgres data."
  type        = number
  default     = 30
}

variable "boot_disk_type" {
  description = "Boot disk type."
  type        = string
  default     = "pd-balanced"
}

variable "network" {
  description = "VPC network name."
  type        = string
  default     = "default"
}

variable "web_source_ranges" {
  description = "CIDR blocks allowed to reach the public web endpoint."
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "auth_mode" {
  description = "API auth mode for the cheap single-VM deployment."
  type        = string
  default     = "development"
}

variable "worker_poll_interval_seconds" {
  description = "Polling interval for the continuously running worker loop."
  type        = number
  default     = 15
}

variable "secret_manager_env_vars" {
  description = "Map of container environment variable names to Secret Manager secret IDs to resolve at VM startup."
  type        = map(string)
  default     = {}
}

variable "plain_env_vars" {
  description = "Map of container environment variable names to plain-text values to inject at VM startup."
  type        = map(string)
  default     = {}
}
