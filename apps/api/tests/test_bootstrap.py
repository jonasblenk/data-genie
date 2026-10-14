from fastapi.testclient import TestClient
from app.config import Settings
from app.main import app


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


def test_chat_schema_keeps_accounts_settings_and_history_without_source_tables():
    from app.db.base import Base

    assert set(Base.metadata.tables) == {
        "users",
        "principals",
        "user_principals",
        "app_settings",
        "chat_sessions",
        "chat_messages",
        "audit_events",
    }
