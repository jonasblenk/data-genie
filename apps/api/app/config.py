from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Data Genie API"
    app_env: str = "development"
    api_prefix: str = "/api"
    allow_origins: list[str] = ["http://localhost:3000"]
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/data_genie"
    auth_mode: str = "development"
    auth_session_secret: str | None = None
    auth_session_cookie_name: str = "data_genie_auth_session"
    auth_session_cookie_max_age_seconds: int = 60 * 60 * 24 * 30
    dev_user_email: str | None = None
    google_sso_client_id: str | None = None
    google_sso_client_secret: str | None = None
    google_sso_hosted_domain: str | None = None
    jira_oauth_client_id: str | None = None
    jira_oauth_client_secret: str | None = None
    jira_oauth_authorization_url: str = "https://auth.atlassian.com/authorize"
    jira_oauth_token_url: str = "https://auth.atlassian.com/oauth/token"
    jira_oauth_state_secret: str | None = None
    oidc_issuer_url: str | None = None
    oidc_client_id: str | None = None
    oidc_audience: str | None = None
    oidc_jwks_url: str | None = None
    oidc_shared_secret: str | None = None
    oidc_signing_algorithm: str = "RS256"
    oidc_email_claim: str = "email"
    oidc_name_claim: str = "name"
    oidc_groups_claim: str = "groups"
    oidc_subject_claim: str = "sub"
    oidc_identity_provider: str = "google_workspace"
    oidc_admin_group_ids: list[str] = []
    oidc_auditor_group_ids: list[str] = []
    worker_base_url: str | None = None
    worker_drain_shared_secret: str | None = None
    worker_request_timeout_seconds: float = 300.0
    stale_running_job_timeout_minutes: int = 10
    chat_temperature: float = 0.2
    chat_request_timeout_seconds: float = 30.0
    chat_iterative_search_enabled: bool = False

    model_config = SettingsConfigDict(env_prefix="DATA_GENIE_", env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
