from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from cryptography.fernet import Fernet, InvalidToken
from fastapi import Request, Response

from app.config import Settings


@dataclass(slots=True)
class GoogleSsoSession:
    subject: str
    email: str
    display_name: str
    profile_image_url: str | None
    group_ids: list[str]
    refresh_token: str
    access_token_expires_at: datetime


def load_google_sso_session(request: Request, settings: Settings) -> GoogleSsoSession | None:
    raw_cookie = request.cookies.get(settings.auth_session_cookie_name)
    if not raw_cookie:
        return None

    try:
        payload = json.loads(_build_fernet(settings).decrypt(raw_cookie.encode("utf-8")).decode("utf-8"))
    except (InvalidToken, ValueError, TypeError):
        request.state.clear_auth_session_cookie = True
        return None

    if not isinstance(payload, dict):
        request.state.clear_auth_session_cookie = True
        return None

    try:
        return GoogleSsoSession(
            subject=str(payload["subject"]).strip(),
            email=str(payload["email"]).strip(),
            display_name=str(payload["display_name"]).strip(),
            profile_image_url=_normalize_optional_string(payload.get("profile_image_url")),
            group_ids=[str(entry).strip() for entry in payload.get("group_ids", []) if str(entry).strip()],
            refresh_token=str(payload["refresh_token"]).strip(),
            access_token_expires_at=datetime.fromisoformat(str(payload["access_token_expires_at"])),
        )
    except (KeyError, ValueError, TypeError):
        request.state.clear_auth_session_cookie = True
        return None


def stage_google_sso_session_cookie(request: Request, session: GoogleSsoSession) -> None:
    settings = settings_from_request(request)
    request.state.auth_session_cookie_value = dump_google_sso_session(session, settings=settings)
    request.state.clear_auth_session_cookie = False


def dump_google_sso_session(session: GoogleSsoSession, *, settings: Settings) -> str:
    payload = asdict(session)
    payload["access_token_expires_at"] = session.access_token_expires_at.astimezone(UTC).isoformat()
    return _build_fernet(settings).encrypt(json.dumps(payload).encode("utf-8")).decode("utf-8")


def apply_auth_session_cookie(response: Response, request: Request, settings: Settings) -> None:
    if getattr(request.state, "clear_auth_session_cookie", False):
        response.delete_cookie(
            key=settings.auth_session_cookie_name,
            httponly=True,
            samesite="lax",
            secure=settings.app_env != "development",
            path="/",
        )

    cookie_value = getattr(request.state, "auth_session_cookie_value", None)
    if isinstance(cookie_value, str) and cookie_value.strip():
        response.set_cookie(
            key=settings.auth_session_cookie_name,
            value=cookie_value,
            max_age=settings.auth_session_cookie_max_age_seconds,
            httponly=True,
            samesite="lax",
            secure=settings.app_env != "development",
            path="/",
        )


def clear_auth_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.auth_session_cookie_name,
        httponly=True,
        samesite="lax",
        secure=settings.app_env != "development",
        path="/",
    )


def settings_from_request(request: Request) -> Settings:
    return request.app.state.settings if hasattr(request.app.state, "settings") else Settings()


def _build_fernet(settings: Settings) -> Fernet:
    secret = (
        settings.auth_session_secret
        or settings.google_sso_client_secret
        or settings.oidc_shared_secret
        or ""
    ).strip()
    if not secret:
        secret = "development-auth-session-secret"
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _normalize_optional_string(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None
