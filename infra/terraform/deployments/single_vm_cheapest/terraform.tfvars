# ─── Deployment target ───────────────────────────────────────────────────────

project_id  = "data-genie-dev-490710"
region      = "europe-west1"
zone        = "europe-west1-b"
environment = "single"

# ─── Container image ──────────────────────────────────────────────────────────
# Bumped automatically by scripts/deploy-single-vm-images.sh.

image_tag = "0.0.16"

# ─── VM sizing ────────────────────────────────────────────────────────────────

machine_type          = "e2-medium"
boot_disk_size_gb     = 15
boot_disk_type        = "pd-balanced"
postgres_disk_size_gb = 15

# ─── Network & auth ───────────────────────────────────────────────────────────
# Restrict web_source_ranges in real deployments.

auth_mode         = "production"
web_source_ranges = ["0.0.0.0/0"]

# ─── Worker ───────────────────────────────────────────────────────────────────

worker_poll_interval_seconds = 15

# ─── Environment variables ────────────────────────────────────────────────────

plain_env_vars = {
  DATA_GENIE_AUTH_MODE                = "google_sso"
  DATA_GENIE_GOOGLE_SSO_HOSTED_DOMAIN = "example.com"
}

# Create these secrets in GCP Secret Manager before first deployment.
secret_manager_env_vars = {
  # Google SSO
  DATA_GENIE_GOOGLE_SSO_CLIENT_ID     = "data-genie-google-sso-client-id"
  DATA_GENIE_GOOGLE_SSO_CLIENT_SECRET = "data-genie-google-sso-client-secret"

  # Google Drive service account
  DATA_GENIE_DRIVE_SA_JSON            = "data-genie-drive-sa-json"

  # Jira OAuth
  DATA_GENIE_JIRA_OAUTH_CLIENT_ID     = "data-genie-jira-oauth-client-id"
  DATA_GENIE_JIRA_OAUTH_CLIENT_SECRET = "data-genie-jira-oauth-client-secret"
  DATA_GENIE_JIRA_OAUTH_STATE_SECRET  = "data-genie-jira-oauth-state-secret"
}
