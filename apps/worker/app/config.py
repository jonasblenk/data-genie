from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Data Genie Worker"
    app_env: str = "development"
    sync_interval_minutes: int = 15
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/data_genie"
    source_request_timeout_seconds: float = 30.0
    source_request_max_retries: int = 3
    source_request_backoff_seconds: float = 1.0
    source_request_max_backoff_seconds: float = 30.0
    log_level: str = "INFO"
    stale_running_job_timeout_minutes: int = 10
    google_sso_client_id: str | None = None
    google_sso_client_secret: str | None = None
    oidc_client_id: str | None = None
    jira_oauth_client_id: str | None = None
    jira_oauth_client_secret: str | None = None
    jira_oauth_token_url: str = "https://auth.atlassian.com/oauth/token"
    worker_drain_shared_secret: str | None = None

    model_config = SettingsConfigDict(env_prefix="DATA_GENIE_", env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
