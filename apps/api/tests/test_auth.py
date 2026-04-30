import jwt
from datetime import UTC, datetime, timedelta
from fastapi.testclient import TestClient
from types import SimpleNamespace
from typing import cast
from unittest.mock import Mock
from uuid import UUID

from app.auth.oidc import OidcVerificationError
from app.auth.service import (
    CurrentActor,
    build_principal_memberships,
    ensure_actor_persisted,
    require_persisted_admin_actor,
    require_persisted_current_actor,
    resolve_persisted_actor,
)
from app.api.routes.auth import connector_service_dependency as auth_connector_service_dependency
from app.api.routes.user_settings import connector_service_dependency as user_settings_connector_service_dependency
from app.db.models import User
from app.config import Settings
from app.db.session import get_db_session
from app.main import app


def test_build_principal_memberships_adds_actor_user_principal_and_deduplicates() -> None:
    actor = CurrentActor(
        email="alex@example.com",
        display_name="Alex Example",
        identity_provider="development",
        is_admin=True,
        is_auditor=False,
        principal_ids=["group:platform-admins", "user:alex@example.com"],
    )

    memberships = build_principal_memberships(actor)

    assert [membership.external_id for membership in memberships] == [
        "user:alex@example.com",
        "group:platform-admins",
        "group:domain:example.com",
    ]
    assert memberships[0].display_name == "Alex Example"
    assert memberships[1].display_name == "Platform Admins"
    assert memberships[2].display_name == "Domain:Example.Com"


def test_session_is_anonymous_without_dev_headers(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.auth.service.get_settings",
        lambda: Settings(auth_mode="development", dev_user_email=""),
    )
    app.dependency_overrides[get_db_session] = lambda: Mock()
    client = TestClient(app)

    try:
        response = client.get("/api/auth/session")
    finally:
        app.dependency_overrides.pop(get_db_session, None)

    assert response.status_code == 200
    payload = response.json()
    assert payload["authenticated"] is False
    assert payload["auth_mode"] == "development"
    assert payload["user"] is None
    assert response.headers["X-Request-ID"]


def test_session_uses_configured_dev_user_without_headers(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.auth.service.get_settings",
        lambda: Settings(auth_mode="development", dev_user_email="drive-user@example.com"),
    )
    monkeypatch.setattr("app.auth.service.ensure_actor_persisted", lambda _session, actor: actor)
    app.dependency_overrides[get_db_session] = lambda: Mock()

    client = TestClient(app)
    try:
        response = client.get("/api/auth/me")
    finally:
        app.dependency_overrides.pop(get_db_session, None)

    assert response.status_code == 200
    payload = response.json()
    assert payload["authenticated"] is True
    assert payload["auth_mode"] == "development"
    assert payload["user"]["email"] == "drive-user@example.com"
    assert payload["user"]["principal_ids"] == [
        "user:drive-user@example.com",
        "group:domain:example.com",
    ]


def test_authenticated_session_uses_dev_headers(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.auth.service.get_settings",
        lambda: Settings(auth_mode="development"),
    )
    app.dependency_overrides[get_db_session] = lambda: Mock()
    monkeypatch.setattr("app.auth.service.ensure_actor_persisted", lambda _session, actor: actor)
    client = TestClient(app)
    try:
        response = client.get(
            "/api/auth/me",
            headers={
                "X-Data-Genie-User": "alex@example.com",
                "X-Data-Genie-Name": "Alex Example",
                "X-Data-Genie-Admin": "true",
                "X-Data-Genie-Principals": "alex@example.com,group:platform",
            },
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)

    assert response.status_code == 200
    payload = response.json()
    assert payload["authenticated"] is True
    assert payload["user"]["email"] == "alex@example.com"
    assert payload["user"]["is_admin"] is True
    assert payload["user"]["principal_ids"] == [
        "user:alex@example.com",
        "group:platform",
        "group:domain:example.com",
    ]


def test_authenticated_session_headers_override_configured_dev_user(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.auth.service.get_settings",
        lambda: Settings(auth_mode="development", dev_user_email="drive-user@example.com"),
    )
    monkeypatch.setattr("app.auth.service.ensure_actor_persisted", lambda _session, actor: actor)
    app.dependency_overrides[get_db_session] = lambda: Mock()

    client = TestClient(app)
    try:
        response = client.get(
            "/api/auth/me",
            headers={
                "X-Data-Genie-User": "alex@example.com",
                "X-Data-Genie-Name": "Alex Example",
                "X-Data-Genie-Principals": "alex@example.com,group:platform",
            },
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)

    assert response.status_code == 200
    payload = response.json()
    assert payload["user"]["email"] == "alex@example.com"
    assert payload["user"]["principal_ids"] == [
        "user:alex@example.com",
        "group:platform",
        "group:domain:example.com",
    ]


def test_authenticated_session_uses_oidc_bearer_token(monkeypatch) -> None:
    token_expires_at = datetime(2030, 3, 20, 12, 0, tzinfo=UTC)
    settings = Settings(
        auth_mode="oidc",
        oidc_issuer_url="https://issuer.example.com",
        oidc_client_id="data-genie-web",
        oidc_audience="data-genie-api",
        oidc_shared_secret="top-secret-with-at-least-thirty-two-bytes",
        oidc_signing_algorithm="HS256",
        oidc_identity_provider="google_workspace",
        oidc_admin_group_ids=["platform-admins"],
        oidc_auditor_group_ids=["audit-team"],
    )
    monkeypatch.setattr("app.auth.service.get_settings", lambda: settings)
    app.dependency_overrides[get_db_session] = lambda: Mock()
    monkeypatch.setattr("app.auth.service.ensure_actor_persisted", lambda _session, actor: actor)

    token = jwt.encode(
        {
            "sub": "user-123",
            "iss": "https://issuer.example.com",
            "aud": "data-genie-api",
            "email": "alex@example.com",
            "name": "Alex Example",
            "picture": "https://example.com/alex.png",
            "groups": ["platform-admins", "engineering"],
            "exp": int(token_expires_at.timestamp()),
        },
        key="top-secret-with-at-least-thirty-two-bytes",
        algorithm="HS256",
    )

    client = TestClient(app)
    try:
        response = client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)

    assert response.status_code == 200
    payload = response.json()
    assert payload["authenticated"] is True
    assert payload["auth_mode"] == "oidc"
    assert payload["user"]["email"] == "alex@example.com"
    assert payload["user"]["profile_image_url"] == "https://example.com/alex.png"
    assert payload["user"]["is_admin"] is True
    assert payload["user"]["is_auditor"] is False
    assert payload["user"]["principal_ids"] == [
        "user:alex@example.com",
        "group:platform-admins",
        "group:engineering",
        "group:domain:example.com",
    ]
    assert payload["token_expires_at"] == "2030-03-20T12:00:00Z"


def test_authenticated_session_uses_google_sso_bearer_token(monkeypatch) -> None:
    token_expires_at = datetime(2030, 3, 20, 12, 0, tzinfo=UTC)
    settings = Settings(
        auth_mode="google_sso",
        google_sso_client_id="google-client-id.apps.googleusercontent.com",
        google_sso_hosted_domain="example.com",
        oidc_identity_provider="google_workspace",
    )
    monkeypatch.setattr("app.auth.service.get_settings", lambda: settings)
    app.dependency_overrides[get_db_session] = lambda: Mock()
    monkeypatch.setattr("app.auth.service.ensure_actor_persisted", lambda _session, actor: actor)

    token = "google-token"

    fake_signing_key = type("FakeSigningKey", (), {"key": "google-public-key"})()
    monkeypatch.setattr(
        "app.auth.oidc.PyJWKClient.get_signing_key_from_jwt",
        lambda self, encoded_token: fake_signing_key,
    )
    monkeypatch.setattr(
        "app.auth.oidc.jwt.decode",
        lambda *args, **kwargs: {
            "sub": "google-user-123",
            "iss": "https://accounts.google.com",
            "aud": "google-client-id.apps.googleusercontent.com",
            "email": "alex@example.com",
            "email_verified": True,
            "name": "Alex Example",
            "picture": "https://example.com/alex.png",
            "hd": "example.com",
            "exp": int(token_expires_at.timestamp()),
        },
    )

    client = TestClient(app)
    try:
        response = client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)

    assert response.status_code == 200
    payload = response.json()
    assert payload["authenticated"] is True
    assert payload["auth_mode"] == "google_sso"
    assert payload["user"]["email"] == "alex@example.com"
    assert payload["user"]["display_name"] == "Alex Example"
    assert payload["user"]["profile_image_url"] == "https://example.com/alex.png"
    assert payload["user"]["identity_provider"] == "google_workspace"
    assert payload["user"]["principal_ids"] == [
        "user:alex@example.com",
        "group:domain:example.com",
    ]
    assert payload["provider"]["hosted_domain"] == "example.com"


def test_google_sso_prefers_google_profile_name_when_configured_name_claim_matches_email(monkeypatch) -> None:
    token_expires_at = datetime(2030, 3, 20, 12, 0, tzinfo=UTC)
    settings = Settings(
        auth_mode="google_sso",
        google_sso_client_id="google-client-id.apps.googleusercontent.com",
        google_sso_hosted_domain="example.com",
        oidc_name_claim="email",
        oidc_identity_provider="google_workspace",
    )
    monkeypatch.setattr("app.auth.service.get_settings", lambda: settings)
    app.dependency_overrides[get_db_session] = lambda: Mock()
    monkeypatch.setattr("app.auth.service.ensure_actor_persisted", lambda _session, actor: actor)

    token = "google-token"

    fake_signing_key = type("FakeSigningKey", (), {"key": "google-public-key"})()
    monkeypatch.setattr(
        "app.auth.oidc.PyJWKClient.get_signing_key_from_jwt",
        lambda self, encoded_token: fake_signing_key,
    )
    monkeypatch.setattr(
        "app.auth.oidc.jwt.decode",
        lambda *args, **kwargs: {
            "sub": "google-user-123",
            "iss": "https://accounts.google.com",
            "aud": "google-client-id.apps.googleusercontent.com",
            "email": "alex@example.com",
            "email_verified": True,
            "name": "Alex Example",
            "picture": "https://example.com/alex.png",
            "hd": "example.com",
            "exp": int(token_expires_at.timestamp()),
        },
    )

    client = TestClient(app)
    try:
        response = client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)

    assert response.status_code == 200
    payload = response.json()
    assert payload["user"]["email"] == "alex@example.com"
    assert payload["user"]["display_name"] == "Alex Example"
    assert payload["user"]["profile_image_url"] == "https://example.com/alex.png"


def test_google_sso_uses_given_and_family_name_when_name_claim_is_missing(monkeypatch) -> None:
    token_expires_at = datetime(2030, 3, 20, 12, 0, tzinfo=UTC)
    settings = Settings(
        auth_mode="google_sso",
        google_sso_client_id="google-client-id.apps.googleusercontent.com",
        google_sso_hosted_domain="example.com",
        oidc_identity_provider="google_workspace",
    )
    monkeypatch.setattr("app.auth.service.get_settings", lambda: settings)
    app.dependency_overrides[get_db_session] = lambda: Mock()
    monkeypatch.setattr("app.auth.service.ensure_actor_persisted", lambda _session, actor: actor)

    token = "google-token"

    fake_signing_key = type("FakeSigningKey", (), {"key": "google-public-key"})()
    monkeypatch.setattr(
        "app.auth.oidc.PyJWKClient.get_signing_key_from_jwt",
        lambda self, encoded_token: fake_signing_key,
    )
    monkeypatch.setattr(
        "app.auth.oidc.jwt.decode",
        lambda *args, **kwargs: {
            "sub": "google-user-123",
            "iss": "https://accounts.google.com",
            "aud": "google-client-id.apps.googleusercontent.com",
            "email": "alex@example.com",
            "email_verified": True,
            "given_name": "Alex",
            "family_name": "Example",
            "picture": "https://example.com/alex.png",
            "hd": "example.com",
            "exp": int(token_expires_at.timestamp()),
        },
    )

    client = TestClient(app)
    try:
        response = client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)

    assert response.status_code == 200
    payload = response.json()
    assert payload["user"]["email"] == "alex@example.com"
    assert payload["user"]["display_name"] == "Alex Example"
    assert payload["user"]["profile_image_url"] == "https://example.com/alex.png"


def test_google_sso_uses_dev_headers_as_local_fallback_in_development(monkeypatch) -> None:
    settings = Settings(
        app_env="development",
        auth_mode="google_sso",
        google_sso_client_id="google-client-id.apps.googleusercontent.com",
        google_sso_client_secret="google-client-secret",
    )
    monkeypatch.setattr("app.auth.service.get_settings", lambda: settings)
    app.dependency_overrides[get_db_session] = lambda: Mock()
    monkeypatch.setattr("app.auth.service.ensure_actor_persisted", lambda _session, actor: actor)

    client = TestClient(app)
    try:
        response = client.get(
            "/api/auth/me",
            headers={
                "X-Data-Genie-User": "alex@example.com",
                "X-Data-Genie-Name": "Alex Example",
                "X-Data-Genie-Admin": "true",
                "X-Data-Genie-Principals": "alex@example.com,group:platform",
            },
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)

    assert response.status_code == 200
    payload = response.json()
    assert payload["authenticated"] is True
    assert payload["auth_mode"] == "google_sso"
    assert payload["user"]["email"] == "alex@example.com"
    assert payload["user"]["identity_provider"] == "development"
    assert payload["user"]["is_admin"] is True


def test_google_sso_rejects_token_outside_configured_hosted_domain(monkeypatch) -> None:
    settings = Settings(
        auth_mode="google_sso",
        google_sso_client_id="google-client-id.apps.googleusercontent.com",
        google_sso_hosted_domain="example.com",
    )
    monkeypatch.setattr("app.auth.service.get_settings", lambda: settings)
    app.dependency_overrides[get_db_session] = lambda: Mock()

    token = "google-token"

    fake_signing_key = type("FakeSigningKey", (), {"key": "google-public-key"})()
    monkeypatch.setattr(
        "app.auth.oidc.PyJWKClient.get_signing_key_from_jwt",
        lambda self, encoded_token: fake_signing_key,
    )
    monkeypatch.setattr(
        "app.auth.oidc.jwt.decode",
        lambda *args, **kwargs: {
            "sub": "google-user-123",
            "iss": "https://accounts.google.com",
            "aud": "google-client-id.apps.googleusercontent.com",
            "email": "alex@other.example",
            "email_verified": True,
            "name": "Alex Example",
            "hd": "other.example",
        },
    )

    client = TestClient(app)
    try:
        response = client.get(
            "/api/auth/session",
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)

    assert response.status_code == 401
    assert response.json() == {
        "detail": "Google SSO account is not allowed for the configured hosted domain.",
        "auth_error_code": "token_invalid",
    }


def test_google_sso_code_exchange_sets_cookie_session(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.api.routes.auth.exchange_google_authorization_code",
        lambda **kwargs: SimpleNamespace(
            id_token="google-id-token",
            refresh_token="google-refresh-token",
            access_token_expires_at=datetime(2030, 3, 20, 12, 0, tzinfo=UTC),
        ),
    )
    monkeypatch.setattr(
        "app.api.routes.auth.OidcTokenVerifier.verify_token",
        lambda self, token: SimpleNamespace(
            subject="google-user-123",
            email="alex@example.com",
            display_name="Alex Example",
            profile_image_url="https://example.com/alex.png",
            group_ids=[],
        ),
    )
    monkeypatch.setattr(
        "app.api.routes.auth.get_settings",
        lambda: Settings(
            auth_mode="google_sso",
            google_sso_client_id="google-client-id.apps.googleusercontent.com",
            google_sso_client_secret="google-client-secret",
        ),
    )
    client = TestClient(app)

    response = client.post(
        "/api/auth/google/exchange",
        json={
            "code": "auth-code",
            "code_verifier": "pkce-verifier",
            "redirect_uri": "http://localhost:5173/auth/callback",
        },
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert "data_genie_auth_session=" in response.headers.get("set-cookie", "")


def test_google_sso_code_exchange_returns_400_when_mode_is_not_google_sso(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.api.routes.auth.get_settings",
        lambda: Settings(auth_mode="development"),
    )
    client = TestClient(app)

    response = client.post(
        "/api/auth/google/exchange",
        json={
            "code": "auth-code",
            "code_verifier": "pkce-verifier",
            "redirect_uri": "http://localhost:5173/auth/callback",
        },
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Google SSO is not enabled."}


def test_google_sso_code_exchange_surfaces_provider_error_detail(monkeypatch) -> None:
    class FakeResponse:
        is_success = False

        def json(self):
            return {
                "error": "invalid_grant",
                "error_description": "Bad Request",
            }

    monkeypatch.setattr(
        "app.auth.google_sso.httpx.post",
        lambda *args, **kwargs: FakeResponse(),
    )
    client = TestClient(app)
    monkeypatch.setattr(
        "app.api.routes.auth.get_settings",
        lambda: Settings(
            auth_mode="google_sso",
            google_sso_client_id="google-client-id.apps.googleusercontent.com",
            google_sso_client_secret="google-client-secret",
        ),
    )

    response = client.post(
        "/api/auth/google/exchange",
        json={
            "code": "auth-code",
            "code_verifier": "pkce-verifier",
            "redirect_uri": "http://localhost:5173/auth/callback",
        },
    )

    assert response.status_code == 502
    assert response.json() == {
        "detail": "Google SSO token exchange failed: Bad Request",
    }


def test_google_sso_logout_clears_auth_cookie(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.api.routes.auth.get_settings",
        lambda: Settings(auth_mode="google_sso"),
    )
    client = TestClient(app)

    response = client.post("/api/auth/logout")

    assert response.status_code == 204
    assert "data_genie_auth_session=" in response.headers.get("set-cookie", "")


def test_session_persists_authenticated_actor(monkeypatch) -> None:
    persisted_calls: list[CurrentActor] = []
    monkeypatch.setattr(
        "app.auth.service.get_settings",
        lambda: Settings(auth_mode="development"),
    )
    session = Mock()
    app.dependency_overrides[get_db_session] = lambda: session
    monkeypatch.setattr(
        "app.auth.service.ensure_actor_persisted",
        lambda db_session, actor: persisted_calls.append(actor) or actor,
    )

    client = TestClient(app)
    try:
        response = client.get(
            "/api/auth/session",
            headers={
                "X-Data-Genie-User": "alex@example.com",
                "X-Data-Genie-Name": "Alex Example",
                "X-Data-Genie-Principals": "alex@example.com,group:platform",
            },
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)

    assert response.status_code == 200
    assert len(persisted_calls) == 1
    session.commit.assert_called_once()


def test_me_persists_authenticated_actor(monkeypatch) -> None:
    persisted_calls: list[CurrentActor] = []
    monkeypatch.setattr(
        "app.auth.service.get_settings",
        lambda: Settings(auth_mode="development"),
    )
    session = Mock()
    app.dependency_overrides[get_db_session] = lambda: session
    monkeypatch.setattr(
        "app.auth.service.ensure_actor_persisted",
        lambda db_session, actor: persisted_calls.append(actor) or actor,
    )

    client = TestClient(app)
    try:
        response = client.get(
            "/api/auth/me",
            headers={
                "X-Data-Genie-User": "alex@example.com",
                "X-Data-Genie-Name": "Alex Example",
                "X-Data-Genie-Principals": "alex@example.com,group:platform",
            },
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)

    assert response.status_code == 200
    assert len(persisted_calls) == 1
    session.commit.assert_called_once()


def test_request_actor_resolution_is_reused_after_middleware(monkeypatch) -> None:
    verify_calls: list[str | None] = []
    settings = Settings(
        auth_mode="oidc",
        oidc_issuer_url="https://issuer.example.com",
        oidc_client_id="data-genie-web",
        oidc_audience="data-genie-api",
        oidc_shared_secret="top-secret-with-at-least-thirty-two-bytes",
        oidc_signing_algorithm="HS256",
        oidc_identity_provider="google_workspace",
        oidc_admin_group_ids=["platform-admins"],
        oidc_auditor_group_ids=["audit-team"],
    )
    monkeypatch.setattr("app.auth.service.get_settings", lambda: settings)
    app.dependency_overrides[get_db_session] = lambda: Mock()
    monkeypatch.setattr("app.auth.service.ensure_actor_persisted", lambda _session, actor: actor)

    def fake_verify(self, authorization):
        verify_calls.append(authorization)
        return type(
            "VerifiedToken",
            (),
            {
                "subject": "oidc-sub-123",
                "email": "alex@example.com",
                "display_name": "Alex Example",
                "group_ids": ["platform-admins"],
            },
        )()

    monkeypatch.setattr("app.auth.service.OidcTokenVerifier.verify_bearer_token", fake_verify)

    client = TestClient(app)
    try:
        response = client.get(
            "/api/auth/me",
            headers={"Authorization": "Bearer cached-token"},
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)

    assert response.status_code == 200
    assert verify_calls == ["Bearer cached-token"]


def test_invalid_oidc_bearer_token_returns_401_for_session(monkeypatch) -> None:
    settings = Settings(
        auth_mode="oidc",
        oidc_issuer_url="https://issuer.example.com",
        oidc_client_id="data-genie-web",
        oidc_audience="data-genie-api",
        oidc_shared_secret="top-secret-with-at-least-thirty-two-bytes",
        oidc_signing_algorithm="HS256",
    )
    monkeypatch.setattr("app.auth.service.get_settings", lambda: settings)
    app.dependency_overrides[get_db_session] = lambda: Mock()

    token = jwt.encode(
        {
            "sub": "user-123",
            "iss": "https://issuer.example.com",
            "aud": "data-genie-api",
            "email": "alex@example.com",
        },
        key="wrong-secret-value-that-does-not-match",
        algorithm="HS256",
    )

    client = TestClient(app)
    try:
        response = client.get(
            "/api/auth/session",
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)

    assert response.status_code == 401
    assert response.json() == {
        "detail": "OIDC bearer token could not be verified.",
        "auth_error_code": "token_invalid",
    }
    assert response.headers["X-Data-Genie-Auth-Error-Code"] == "token_invalid"


def test_expired_oidc_bearer_token_returns_specific_401_for_session(monkeypatch) -> None:
    settings = Settings(
        auth_mode="oidc",
        oidc_issuer_url="https://issuer.example.com",
        oidc_client_id="data-genie-web",
        oidc_audience="data-genie-api",
        oidc_shared_secret="top-secret-with-at-least-thirty-two-bytes",
        oidc_signing_algorithm="HS256",
    )
    monkeypatch.setattr("app.auth.service.get_settings", lambda: settings)
    app.dependency_overrides[get_db_session] = lambda: Mock()

    token = jwt.encode(
        {
            "sub": "user-123",
            "iss": "https://issuer.example.com",
            "aud": "data-genie-api",
            "email": "alex@example.com",
            "exp": int((datetime.now(tz=UTC) - timedelta(minutes=5)).timestamp()),
        },
        key="top-secret-with-at-least-thirty-two-bytes",
        algorithm="HS256",
    )

    client = TestClient(app)
    try:
        response = client.get(
            "/api/auth/session",
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)

    assert response.status_code == 401
    assert response.json() == {
        "detail": "OIDC bearer token has expired.",
        "auth_error_code": "token_expired",
    }
    assert response.headers["X-Data-Genie-Auth-Error-Code"] == "token_expired"


def test_invalid_oidc_bearer_token_is_verified_once_per_request(monkeypatch) -> None:
    verify_calls: list[str | None] = []
    settings = Settings(
        auth_mode="oidc",
        oidc_issuer_url="https://issuer.example.com",
        oidc_client_id="data-genie-web",
        oidc_audience="data-genie-api",
        oidc_shared_secret="top-secret-with-at-least-thirty-two-bytes",
        oidc_signing_algorithm="HS256",
    )
    monkeypatch.setattr("app.auth.service.get_settings", lambda: settings)
    app.dependency_overrides[get_db_session] = lambda: Mock()

    def fake_verify(self, authorization):
        verify_calls.append(authorization)
        raise OidcVerificationError("OIDC bearer token could not be verified.")

    monkeypatch.setattr("app.auth.service.OidcTokenVerifier.verify_bearer_token", fake_verify)

    client = TestClient(app)
    try:
        response = client.get(
            "/api/auth/me",
            headers={"Authorization": "Bearer broken-token"},
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)

    assert response.status_code == 401
    assert response.json() == {
        "detail": "OIDC bearer token could not be verified.",
        "auth_error_code": "token_invalid",
    }
    assert verify_calls == ["Bearer broken-token"]


def test_ensure_actor_persisted_uses_external_subject_for_oidc_users(monkeypatch) -> None:
    session = Mock()
    session.execute.return_value.scalar_one_or_none.return_value = None

    def assign_user_id() -> None:
        user = next(
            value
            for value in (call.args[0] for call in session.add.call_args_list)
            if isinstance(value, User)
        )
        user.id = UUID("11111111-1111-1111-1111-111111111111")

    session.flush.side_effect = assign_user_id
    monkeypatch.setattr("app.auth.service._upsert_principals", lambda **_: [])
    replace_memberships = Mock()
    monkeypatch.setattr("app.auth.service._replace_user_principal_memberships", replace_memberships)

    actor = CurrentActor(
        email="alex@example.com",
        display_name="Alex Example",
        identity_provider="google_workspace",
        is_admin=False,
        is_auditor=False,
        principal_ids=["user:alex@example.com"],
        external_subject="oidc-sub-123",
        profile_image_url="https://example.com/alex.png",
    )

    persisted_actor = ensure_actor_persisted(session, actor)
    created_user = next(
        value
        for value in (call.args[0] for call in session.add.call_args_list)
        if isinstance(value, User)
    )
    assert created_user.external_subject == "oidc-sub-123"
    assert created_user.profile_image_url == "https://example.com/alex.png"
    assert persisted_actor.user_id == UUID("11111111-1111-1111-1111-111111111111")
    replace_memberships.assert_called_once()


def test_ensure_actor_persisted_merges_existing_user_by_email(monkeypatch) -> None:
    session = Mock()
    existing_user = User(
        id=UUID("11111111-1111-1111-1111-111111111111"),
        email="alex@example.com",
        display_name="Alex Legacy",
        profile_image_url=None,
        identity_provider="development",
        external_subject="alex@example.com",
        is_active=True,
        is_admin=False,
        is_auditor=False,
    )
    first_result = Mock()
    first_result.scalar_one_or_none.return_value = None
    second_result = Mock()
    second_result.scalar_one_or_none.return_value = existing_user
    session.execute.side_effect = [first_result, second_result]

    monkeypatch.setattr("app.auth.service._upsert_principals", lambda **_: [])
    replace_memberships = Mock()
    monkeypatch.setattr("app.auth.service._replace_user_principal_memberships", replace_memberships)

    actor = CurrentActor(
        email="alex@example.com",
        display_name="Alex Example",
        identity_provider="google_workspace",
        is_admin=True,
        is_auditor=False,
        principal_ids=["user:alex@example.com"],
        external_subject="oidc-sub-123",
        profile_image_url="https://example.com/alex.png",
    )

    persisted_actor = ensure_actor_persisted(session, actor)

    assert persisted_actor.user_id == UUID("11111111-1111-1111-1111-111111111111")
    assert existing_user.identity_provider == "google_workspace"
    assert existing_user.external_subject == "oidc-sub-123"
    assert existing_user.display_name == "Alex Example"
    assert existing_user.profile_image_url == "https://example.com/alex.png"
    assert existing_user.is_admin is False
    assert persisted_actor.is_admin is True
    session.add.assert_not_called()
    replace_memberships.assert_called_once()


def test_ensure_actor_persisted_preserves_existing_admin_role(monkeypatch) -> None:
    session = Mock()
    existing_user = User(
        id=UUID("11111111-1111-1111-1111-111111111111"),
        email="alex@example.com",
        display_name="Alex Legacy",
        profile_image_url="https://example.com/legacy.png",
        identity_provider="google_workspace",
        external_subject="oidc-sub-123",
        is_active=True,
        is_admin=True,
        is_auditor=False,
    )
    first_result = Mock()
    first_result.scalar_one_or_none.return_value = existing_user
    session.execute.return_value = first_result

    monkeypatch.setattr("app.auth.service._upsert_principals", lambda **_: [])
    replace_memberships = Mock()
    monkeypatch.setattr("app.auth.service._replace_user_principal_memberships", replace_memberships)

    actor = CurrentActor(
        email="alex@example.com",
        display_name="Alex Example",
        identity_provider="google_workspace",
        is_admin=False,
        is_auditor=False,
        principal_ids=["user:alex@example.com"],
        external_subject="oidc-sub-123",
        profile_image_url="https://example.com/alex.png",
    )

    persisted_actor = ensure_actor_persisted(session, actor)

    assert persisted_actor.user_id == UUID("11111111-1111-1111-1111-111111111111")
    assert persisted_actor.is_admin is True
    assert existing_user.is_admin is True
    assert existing_user.profile_image_url == "https://example.com/alex.png"
    replace_memberships.assert_called_once()


def test_ensure_actor_persisted_does_not_overwrite_real_display_name_with_email_fallback(monkeypatch) -> None:
    session = Mock()
    existing_user = User(
        id=UUID("11111111-1111-1111-1111-111111111111"),
        email="alex@example.com",
        display_name="Alex Example",
        profile_image_url="https://example.com/alex.png",
        identity_provider="google_workspace",
        external_subject="oidc-sub-123",
        is_active=True,
        is_admin=False,
        is_auditor=False,
    )
    first_result = Mock()
    first_result.scalar_one_or_none.return_value = existing_user
    session.execute.return_value = first_result

    monkeypatch.setattr("app.auth.service._upsert_principals", lambda **_: [])
    replace_memberships = Mock()
    monkeypatch.setattr("app.auth.service._replace_user_principal_memberships", replace_memberships)

    actor = CurrentActor(
        email="alex@example.com",
        display_name="alex@example.com",
        identity_provider="google_workspace",
        is_admin=False,
        is_auditor=False,
        principal_ids=["user:alex@example.com"],
        external_subject="oidc-sub-123",
        profile_image_url=None,
    )

    persisted_actor = ensure_actor_persisted(session, actor)

    assert persisted_actor.user_id == UUID("11111111-1111-1111-1111-111111111111")
    assert persisted_actor.display_name == "Alex Example"
    assert persisted_actor.profile_image_url == "https://example.com/alex.png"
    assert existing_user.display_name == "Alex Example"
    assert existing_user.profile_image_url == "https://example.com/alex.png"
    replace_memberships.assert_called_once()


def test_persisted_actor_resolution_is_reused_within_request(monkeypatch) -> None:
    request = Mock()
    request.state = SimpleNamespace()
    session = Mock()
    persisted_calls: list[CurrentActor] = []
    actor = CurrentActor(
        email="alex@example.com",
        display_name="Alex Example",
        identity_provider="development",
        is_admin=False,
        is_auditor=False,
        principal_ids=["user:alex@example.com"],
    )

    monkeypatch.setattr(
        "app.auth.service.ensure_actor_persisted",
        lambda db_session, current_actor: persisted_calls.append(current_actor) or current_actor,
    )

    resolved_actor = resolve_persisted_actor(request=request, session=session, actor=actor)
    required_actor = require_persisted_current_actor(request=request, session=session, actor=actor)

    assert resolved_actor is actor
    assert required_actor is actor
    assert len(persisted_calls) == 1
    session.commit.assert_called_once()


def test_require_persisted_admin_actor_uses_persisted_admin_role(monkeypatch) -> None:
    request = Mock()
    request.state = SimpleNamespace()
    session = Mock()
    actor = CurrentActor(
        email="alex@example.com",
        display_name="Alex Example",
        identity_provider="google_workspace",
        is_admin=False,
        is_auditor=False,
        principal_ids=["user:alex@example.com"],
        external_subject="oidc-sub-123",
    )

    monkeypatch.setattr(
        "app.auth.service.ensure_actor_persisted",
        lambda db_session, current_actor: CurrentActor(
            email=current_actor.email,
            display_name=current_actor.display_name,
            identity_provider=current_actor.identity_provider,
            is_admin=True,
            is_auditor=current_actor.is_auditor,
            principal_ids=current_actor.principal_ids,
            external_subject=current_actor.external_subject,
            user_id=UUID("11111111-1111-1111-1111-111111111111"),
            token_expires_at=current_actor.token_expires_at,
        ),
    )

    persisted_actor = require_persisted_admin_actor(request=request, session=session, actor=actor)

    assert persisted_actor.user_id == UUID("11111111-1111-1111-1111-111111111111")
    assert persisted_actor.is_admin is True
    session.commit.assert_called_once()


def test_sync_jira_identity_route_uses_persisted_actor_and_service(monkeypatch) -> None:
    connector_id = "11111111-1111-1111-1111-111111111111"
    user_id = "22222222-2222-2222-2222-222222222222"
    session = Mock()
    captured: dict[str, object] = {}

    class FakeConnectorService:
        def sync_connector_plugin_identity(self, **kwargs):
            captured.update(kwargs)
            return {
                "connector_id": connector_id,
                "user_id": user_id,
                "identity_kind": "jira_account",
                "external_user_id": "jira-account-123",
                "external_email": "alex@example.com",
                "display_name": "Alex Example",
                "metadata_json": {
                    "lookup_strategy": "email_exact",
                    "lookup_email": "alex@example.com",
                },
                "last_verified_at": "2030-03-20T12:00:00Z",
                "principals": [
                    {
                        "principal_kind": "jira_group",
                        "external_principal_id": "jira-group-1",
                        "display_name": "jira-engineering",
                        "metadata_json": {},
                        "last_verified_at": "2030-03-20T12:00:00Z",
                    }
                ],
            }

    def fake_ensure_actor_persisted(_session, actor):
        actor.user_id = user_id
        return actor

    monkeypatch.setattr("app.auth.service.ensure_actor_persisted", fake_ensure_actor_persisted)
    app.dependency_overrides[get_db_session] = lambda: session
    app.dependency_overrides[auth_connector_service_dependency] = lambda: FakeConnectorService()
    client = TestClient(app)

    try:
        response = client.post(
            f"/api/auth/plugins/jira/connectors/{connector_id}/identity/sync",
            headers={
                "X-Data-Genie-User": "alex@example.com",
                "X-Data-Genie-Name": "Alex Example",
                "X-Data-Genie-Principals": "alex@example.com,group:platform",
            },
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        app.dependency_overrides.pop(auth_connector_service_dependency, None)

    assert response.status_code == 200
    payload = cast(dict[str, object], response.json())
    assert payload["connector_id"] == connector_id
    assert payload["user_id"] == user_id
    assert payload["identity_kind"] == "jira_account"
    assert payload["external_user_id"] == "jira-account-123"
    principals = cast(list[dict[str, object]], payload["principals"])
    assert principals[0]["external_principal_id"] == "jira-group-1"
    assert captured["plugin_id"] == "jira"
    assert str(captured["connector_id"]) == connector_id
    assert captured["request_id"] == response.headers["X-Request-ID"]
    actor = cast(CurrentActor, captured["actor"])
    assert actor.email == "alex@example.com"
    assert actor.user_id == user_id
    session.commit.assert_called_once()


def test_list_all_user_plugin_connections_route_returns_aggregated_plugin_connections(monkeypatch) -> None:
    class FakeConnectorService:
        def list_all_user_plugin_connections(self, *, actor):
            assert actor.email == "alex@example.com"
            return [
                {
                    "plugin_id": "jira",
                    "plugin_label": "Jira",
                    "connector_id": "2f087e2f-e52a-46eb-8b30-1acdbe32f91f",
                    "connector_name": "Platform Jira",
                    "connector_status": "active",
                    "workspace_connector_ready": True,
                    "user_auth_ready": True,
                    "user_auth_status": "connected",
                    "external_account_display_name": "Alex Example",
                    "external_account_email": "alex@example.com",
                    "external_account_id": "jira-account-123",
                    "last_verified_at": "2030-03-20T12:00:00Z",
                }
            ]

    monkeypatch.setattr(
        "app.auth.service.get_settings",
        lambda: Settings(auth_mode="development"),
    )
    monkeypatch.setattr("app.auth.service.ensure_actor_persisted", lambda _session, actor: actor)
    app.dependency_overrides[get_db_session] = lambda: Mock()
    app.dependency_overrides[user_settings_connector_service_dependency] = lambda: FakeConnectorService()
    client = TestClient(app)

    try:
        response = client.get(
            "/api/user-settings/plugins",
            headers={
                "X-Data-Genie-User": "alex@example.com",
                "X-Data-Genie-Name": "Alex Example",
            },
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        app.dependency_overrides.pop(user_settings_connector_service_dependency, None)

    assert response.status_code == 200
    assert response.json() == [
        {
            "plugin_id": "jira",
            "plugin_label": "Jira",
            "connector_id": "2f087e2f-e52a-46eb-8b30-1acdbe32f91f",
            "connector_name": "Platform Jira",
            "connector_status": "active",
            "workspace_connector_ready": True,
            "user_auth_ready": True,
            "user_auth_status": "connected",
            "external_account_display_name": "Alex Example",
            "external_account_email": "alex@example.com",
            "external_account_id": "jira-account-123",
            "last_verified_at": "2030-03-20T12:00:00Z",
        }
    ]
