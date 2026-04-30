from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx
from fastapi import HTTPException, status

from app.config import Settings

GOOGLE_DRIVE_REFRESH_TOKEN_CREDENTIAL_KIND = "oauth_refresh_token"
GOOGLE_DRIVE_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"


@dataclass(frozen=True, slots=True)
class GoogleDriveOAuthTokenBundle:
    refresh_token: str
    access_token: str
    access_token_expires_at: datetime


def refresh_google_drive_access_token(
    *,
    settings: Settings,
    refresh_token: str,
) -> GoogleDriveOAuthTokenBundle:
    client_id = (settings.google_sso_client_id or settings.oidc_client_id or "").strip()
    client_secret = (settings.google_sso_client_secret or "").strip()
    if not client_id or not client_secret:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Google OAuth client credentials are not configured.",
        )

    try:
        response = httpx.post(
            GOOGLE_DRIVE_TOKEN_ENDPOINT,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data={
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "client_id": client_id,
                "client_secret": client_secret,
            },
            timeout=30.0,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Google OAuth token refresh failed.",
        ) from exc

    if not response.is_success:
        detail = "Google OAuth token refresh failed."
        try:
            payload = response.json()
        except ValueError:
            payload = None

        if isinstance(payload, dict):
            error = payload.get("error")
            error_description = payload.get("error_description")
            if isinstance(error_description, str) and error_description.strip():
                detail = f"Google OAuth token refresh failed: {error_description.strip()}"
            elif isinstance(error, str) and error.strip():
                detail = f"Google OAuth token refresh failed: {error.strip()}"

        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=detail)

    payload = response.json()
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Google OAuth token refresh returned an invalid response.",
        )

    access_token = payload.get("access_token")
    expires_in = payload.get("expires_in")
    next_refresh_token = payload.get("refresh_token")
    if not isinstance(access_token, str) or not access_token.strip():
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Google OAuth token refresh did not return a usable access token.",
        )
    if not isinstance(expires_in, int):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Google OAuth token refresh did not return a usable token expiry.",
        )

    return GoogleDriveOAuthTokenBundle(
        refresh_token=next_refresh_token.strip()
        if isinstance(next_refresh_token, str) and next_refresh_token.strip()
        else refresh_token,
        access_token=access_token.strip(),
        access_token_expires_at=datetime.now(tz=UTC) + timedelta(seconds=max(expires_in, 0)),
    )


__all__ = [
    "GOOGLE_DRIVE_REFRESH_TOKEN_CREDENTIAL_KIND",
    "GOOGLE_DRIVE_TOKEN_ENDPOINT",
    "GoogleDriveOAuthTokenBundle",
    "refresh_google_drive_access_token",
]
