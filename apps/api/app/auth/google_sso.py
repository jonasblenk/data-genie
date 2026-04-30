from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from fastapi import HTTPException, status

from app.config import Settings


GOOGLE_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"


@dataclass(frozen=True, slots=True)
class GoogleSsoTokenBundle:
    id_token: str | None
    refresh_token: str
    access_token_expires_at: datetime


def exchange_google_authorization_code(
    *,
    settings: Settings,
    code: str,
    code_verifier: str,
    redirect_uri: str,
) -> GoogleSsoTokenBundle:
    if settings.auth_mode != "google_sso":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google SSO is not enabled.",
        )

    client_id = (settings.google_sso_client_id or settings.oidc_client_id or "").strip()
    client_secret = (settings.google_sso_client_secret or "").strip()
    if not client_id or not client_secret:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Google SSO client credentials are not configured.",
        )

    payload = _post_google_token_request(
        data={
            "grant_type": "authorization_code",
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "code_verifier": code_verifier,
        }
    )
    return _build_token_bundle(payload, require_id_token=True)


def refresh_google_authorization(
    *,
    settings: Settings,
    refresh_token: str,
) -> GoogleSsoTokenBundle:
    client_id = (settings.google_sso_client_id or settings.oidc_client_id or "").strip()
    client_secret = (settings.google_sso_client_secret or "").strip()
    if not client_id or not client_secret:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Google SSO client credentials are not configured.",
        )

    payload = _post_google_token_request(
        data={
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": client_id,
            "client_secret": client_secret,
        }
    )
    if "refresh_token" not in payload:
        payload["refresh_token"] = refresh_token
    return _build_token_bundle(payload, require_id_token=False)


def _post_google_token_request(*, data: dict[str, str]) -> dict[str, Any]:
    try:
        response = httpx.post(
            GOOGLE_TOKEN_ENDPOINT,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data=data,
            timeout=30.0,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Google SSO token exchange failed.",
        ) from exc

    if not response.is_success:
        detail = "Google SSO token exchange failed."
        try:
            payload = response.json()
        except ValueError:
            payload = None

        if isinstance(payload, dict):
            error = payload.get("error")
            error_description = payload.get("error_description")
            if isinstance(error_description, str) and error_description.strip():
                detail = f"Google SSO token exchange failed: {error_description.strip()}"
            elif isinstance(error, str) and error.strip():
                detail = f"Google SSO token exchange failed: {error.strip()}"

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=detail,
        )

    payload = response.json()
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Google SSO token exchange returned an invalid response.",
        )
    return payload


def _build_token_bundle(payload: dict[str, Any], *, require_id_token: bool) -> GoogleSsoTokenBundle:
    id_token = payload.get("id_token")
    refresh_token = payload.get("refresh_token")
    expires_in = payload.get("expires_in")
    if require_id_token and (not isinstance(id_token, str) or not id_token.strip()):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Google SSO token exchange did not return a usable ID token.",
        )
    if not isinstance(refresh_token, str) or not refresh_token.strip():
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Google SSO token exchange did not return a usable refresh token.",
        )
    if not isinstance(expires_in, int):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Google SSO token exchange did not return a usable token expiry.",
        )

    return GoogleSsoTokenBundle(
        id_token=id_token.strip() if isinstance(id_token, str) and id_token.strip() else None,
        refresh_token=refresh_token.strip(),
        access_token_expires_at=datetime.now(tz=UTC) + timedelta(seconds=max(expires_in, 0)),
    )
