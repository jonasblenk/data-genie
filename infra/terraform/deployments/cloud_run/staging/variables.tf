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
