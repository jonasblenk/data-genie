from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.config import Settings
from app.db.base import Base
from app.main import app


def test_bootstrap_status_reports_database_and_auth_defaults(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.api.routes.bootstrap.get_settings",
        lambda: Settings(auth_mode="development"),
    )
    monkeypatch.setattr(
        "app.api.routes.bootstrap.AdminSettingsService.get_search_language_settings_summary",
        lambda _self: {
            "available_search_languages": ["en", "de"],
            "default_search_languages": ["en", "de"],
        },
    )
    client = TestClient(app)

    response = client.get("/api/bootstrap")

    assert response.status_code == 200
    assert response.json()["database_configured"] is True
    assert response.json()["auth_mode"] == "development"
    assert response.json()["available_search_languages"] == ["en", "de"]
    assert response.json()["default_search_languages"] == ["en", "de"]


def test_bootstrap_status_reports_oidc_ready_when_verifier_config_is_present(monkeypatch) -> None:
    settings = Settings(
        auth_mode="oidc",
        oidc_issuer_url="https://issuer.example.com",
        oidc_client_id="data-genie-web",
        oidc_jwks_url="https://issuer.example.com/.well-known/jwks.json",
    )
    monkeypatch.setattr("app.api.routes.bootstrap.get_settings", lambda: settings)
    client = TestClient(app)

    response = client.get("/api/bootstrap")

    assert response.status_code == 200
    payload = response.json()
    assert payload["auth_mode"] == "oidc"
    assert payload["oidc_ready"] is True


def test_bootstrap_status_falls_back_to_default_languages_when_admin_settings_query_fails(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.api.routes.bootstrap.get_settings",
        lambda: Settings(auth_mode="development"),
    )

    def raise_operational_error(_self):
        raise OperationalError("select 1", {}, Exception("missing relation"))

    monkeypatch.setattr(
        "app.api.routes.bootstrap.AdminSettingsService.get_search_language_settings_summary",
        raise_operational_error,
    )
    client = TestClient(app)

    response = client.get("/api/bootstrap")

    assert response.status_code == 200
    payload = response.json()
    assert payload["available_search_languages"] == ["en", "de"]
    assert payload["default_search_languages"] == ["en", "de"]


def test_bootstrap_status_reports_google_sso_ready_when_client_id_is_present(monkeypatch) -> None:
    settings = Settings(
        auth_mode="google_sso",
        google_sso_client_id="google-client-id.apps.googleusercontent.com",
        google_sso_client_secret="google-client-secret",
    )
    monkeypatch.setattr("app.api.routes.bootstrap.get_settings", lambda: settings)
    client = TestClient(app)

    response = client.get("/api/bootstrap")

    assert response.status_code == 200
    payload = response.json()
    assert payload["auth_mode"] == "google_sso"
    assert payload["oidc_ready"] is True


def test_foundation_schema_registers_expected_tables() -> None:
    expected_tables = {
        "users",
        "principals",
        "user_principals",
        "connectors",
        "connector_credentials",
        "sync_jobs",
        "source_documents",
        "document_chunks",
        "chat_sessions",
        "chat_messages",
        "action_approvals",
        "audit_events",
    }

    assert expected_tables.issubset(Base.metadata.tables.keys())


def test_api_settings_use_longer_worker_drain_timeout_by_default() -> None:
    settings = Settings()

    assert settings.worker_request_timeout_seconds == 300.0
