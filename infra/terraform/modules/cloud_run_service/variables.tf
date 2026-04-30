variable "service_name" {
  description = "Cloud Run service name."
  type        = string
}

variable "region" {
  description = "GCP region for the Cloud Run service."
  type        = string
}

variable "image" {
  description = "Container image reference."
  type        = string
}

variable "service_account_email" {
  description = "Runtime service account email."
  type        = string
}

variable "ingress" {
  description = "Cloud Run ingress setting."
  type        = string
  default     = "INGRESS_TRAFFIC_ALL"
}

variable "allow_unauthenticated" {
  description = "Whether to allow unauthenticated invocations."
  type        = bool
  default     = false
}

variable "cpu" {
  description = "CPU limit for the container."
  type        = string
  default     = "1"
}

variable "memory" {
  description = "Memory limit for the container."
  type        = string
  default     = "512Mi"
}

variable "min_instance_count" {
  description = "Minimum number of instances."
  type        = number
  default     = 0
}

variable "max_instance_count" {
  description = "Maximum number of instances."
  type        = number
  default     = 3
}

variable "env_vars" {
  description = "Plain environment variables for the service."
  type        = map(string)
  default     = {}
}

variable "secret_env_vars" {
  description = "Secret Manager-backed environment variables for the service."
  type = map(object({
    secret_name = string
    version     = optional(string, "latest")
  }))
  default = {}
}

variable "command" {
  description = "Optional container command override."
  type        = list(string)
  default     = []
}

variable "args" {
  description = "Optional container args override."
  type        = list(string)
  default     = []
}

variable "invoker_members" {
  description = "Additional IAM members allowed to invoke the service."
  type        = list(string)
  default     = []
}

variable "labels" {
  description = "Labels to apply to the service."
  type        = map(string)
  default     = {}
}
