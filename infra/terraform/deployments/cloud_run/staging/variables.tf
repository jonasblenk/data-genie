variable "project_id" {
  description = "GCP project ID."
  type        = string
}

variable "region" {
  description = "Primary deployment region."
  type        = string
  default     = "europe-west1"
}

variable "environment" {
  description = "Environment label."
  type        = string
  default     = "staging"
}

variable "image_tag" {
  description = "Container image tag to deploy."
  type        = string
  default     = "latest"
}

variable "worker_scheduler_schedule" {
  description = "Cron schedule for bounded worker queue drains."
  type        = string
  default     = "*/15 * * * *"
}

variable "worker_scheduler_max_runs" {
  description = "Maximum sync jobs to drain per scheduler invocation."
  type        = number
  default     = 5
}
