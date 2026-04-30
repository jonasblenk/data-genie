from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import hashlib
import hmac
import json
from typing import Any

import httpx
from fastapi import HTTPException, status

from app.config import Settings

JIRA_OAUTH_SCOPES = "read:jira-work read:jira-user write:jira-work manage:jira-configuration offline_access"
JIRA_REFRESH_TOKEN_CREDENTIAL_KIND = "oauth_refresh_token"
JIRA_ACCESSIBLE_RESOURCES_URL = "https://api.atlassian.com/oauth/token/accessible-resources"


@dataclass(frozen=True, slots=True)
class JiraOAuthTokenBundle:
    refresh_token: str
    access_token: str
    access_token_expires_at: datetime


@dataclass(frozen=True, slots=True)
class JiraOAuthResource:
    cloud_id: str
    url: str


def build_jira_oauth_authorization_url(
    *,
    settings: Settings,
    connector_id: str,
    redirect_uri: str,
) -> tuple[str, str]:
    client_id = _require_jira_client_id(settings)
    state = _build_oauth_state(settings, connector_id=connector_id, redirect_uri=redirect_uri)
    authorization_url = httpx.URL(settings.jira_oauth_authorization_url).copy_merge_params(
        {
            "audience": "api.atlassian.com",
            "client_id": client_id,
            "scope": JIRA_OAUTH_SCOPES,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "prompt": "consent",
            "state": state,
        }
    )
    return str(authorization_url), state


def exchange_jira_authorization_code(
    *,
    settings: Settings,
    code: str,
    redirect_uri: str,
) -> JiraOAuthTokenBundle:
    payload = _post_jira_token_request(
        settings=settings,
        data={
            "grant_type": "authorization_code",
            "code": code,
            "client_id": _require_jira_client_id(settings),
            "client_secret": _require_jira_client_secret(settings),
            "redirect_uri": redirect_uri,
        },
    )
    return _build_token_bundle(payload, require_refresh_token=True)


def refresh_jira_access_token(
    *,
    settings: Settings,
    refresh_token: str,
) -> JiraOAuthTokenBundle:
    payload = _post_jira_token_request(
        settings=settings,
        data={
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": _require_jira_client_id(settings),
            "client_secret": _require_jira_client_secret(settings),
        },
    )
    if "refresh_token" not in payload:
        payload["refresh_token"] = refresh_token
    return _build_token_bundle(payload, require_refresh_token=False)


def resolve_jira_oauth_resource(
    *,
    access_token: str,
    base_url: str,
) -> JiraOAuthResource:
    try:
        response = httpx.get(
            JIRA_ACCESSIBLE_RESOURCES_URL,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            },
            timeout=30.0,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Jira OAuth resource discovery failed.",
        ) from exc

    if not response.is_success:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Jira OAuth resource discovery failed.",
        )

    payload = response.json()
    if not isinstance(payload, list):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Jira OAuth resource discovery returned an invalid response.",
        )

    normalized_base_url = base_url.rstrip("/")
    matched_resource: dict[str, Any] | None = None
    first_resource: dict[str, Any] | None = None
    for item in payload:
        if not isinstance(item, dict):
            continue
        resource_url = item.get("url")
        if not isinstance(resource_url, str) or not resource_url.strip():
            continue
        if first_resource is None:
            first_resource = item
        if resource_url.rstrip("/") == normalized_base_url:
            matched_resource = item
            break

    resource = matched_resource or first_resource
    if resource is None:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Jira OAuth resource discovery returned no accessible Jira sites.",
        )

    cloud_id = resource.get("id")
    resource_url = resource.get("url")
    if not isinstance(cloud_id, str) or not cloud_id.strip() or not isinstance(resource_url, str) or not resource_url.strip():
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Jira OAuth resource discovery returned an invalid Jira site.",
        )

    return JiraOAuthResource(cloud_id=cloud_id.strip(), url=resource_url.rstrip("/"))


def build_jira_oauth_api_base_url(*, access_token: str, base_url: str) -> str:
    resource = resolve_jira_oauth_resource(access_token=access_token, base_url=base_url)
    return f"https://api.atlassian.com/ex/jira/{resource.cloud_id}"


def verify_jira_oauth_state(
    *,
    settings: Settings,
    state: str,
    connector_id: str,
    redirect_uri: str,
) -> None:
    payload = _decode_and_verify_oauth_state(settings, state)
    if payload.get("connector_id") != connector_id or payload.get("redirect_uri") != redirect_uri:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Jira OAuth callback state could not be verified.",
        )


def _build_oauth_state(settings: Settings, *, connector_id: str, redirect_uri: str) -> str:
    signing_key = _require_state_signing_key(settings)
    payload = {
        "connector_id": connector_id,
        "redirect_uri": redirect_uri,
        "issued_at": datetime.now(tz=UTC).isoformat(),
        "nonce": _base64url_encode(
            hashlib.sha256(f"{connector_id}:{redirect_uri}".encode("utf-8")).digest()
        ),
    }
    encoded_payload = _base64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = hmac.new(signing_key.encode("utf-8"), encoded_payload.encode("utf-8"), hashlib.sha256).digest()
    return f"{encoded_payload}.{_base64url_encode(signature)}"


def _decode_and_verify_oauth_state(settings: Settings, state: str) -> dict[str, Any]:
    try:
        encoded_payload, encoded_signature = state.split(".", 1)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Jira OAuth callback state could not be verified.",
        ) from exc

    signing_key = _require_state_signing_key(settings)
    expected_signature = hmac.new(
        signing_key.encode("utf-8"), encoded_payload.encode("utf-8"), hashlib.sha256
    ).digest()
    if not hmac.compare_digest(_base64url_encode(expected_signature), encoded_signature):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Jira OAuth callback state could not be verified.",
        )

    try:
        payload = json.loads(_base64url_decode(encoded_payload).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Jira OAuth callback state could not be verified.",
        ) from exc

    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Jira OAuth callback state could not be verified.",
        )
    return payload


def _post_jira_token_request(*, settings: Settings, data: dict[str, str]) -> dict[str, Any]:
    try:
        response = httpx.post(
            settings.jira_oauth_token_url,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data=data,
            timeout=30.0,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Jira OAuth token exchange failed.",
        ) from exc

    if not response.is_success:
        detail = "Jira OAuth token exchange failed."
        try:
            payload = response.json()
        except ValueError:
            payload = None

        if isinstance(payload, dict):
            error = payload.get("error")
            error_description = payload.get("error_description")
            if isinstance(error_description, str) and error_description.strip():
                detail = f"Jira OAuth token exchange failed: {error_description.strip()}"
            elif isinstance(error, str) and error.strip():
                detail = f"Jira OAuth token exchange failed: {error.strip()}"

        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=detail)

    payload = response.json()
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Jira OAuth token exchange returned an invalid response.",
        )
    return payload


def _build_token_bundle(payload: dict[str, Any], *, require_refresh_token: bool) -> JiraOAuthTokenBundle:
    refresh_token = payload.get("refresh_token")
    access_token = payload.get("access_token")
    expires_in = payload.get("expires_in")
    if require_refresh_token and (not isinstance(refresh_token, str) or not refresh_token.strip()):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Jira OAuth token exchange did not return a usable refresh token.",
        )
    if not isinstance(access_token, str) or not access_token.strip():
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Jira OAuth token exchange did not return a usable access token.",
        )
    if not isinstance(expires_in, int):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Jira OAuth token exchange did not return a usable token expiry.",
        )

    return JiraOAuthTokenBundle(
        refresh_token=refresh_token.strip() if isinstance(refresh_token, str) and refresh_token.strip() else "",
        access_token=access_token.strip(),
        access_token_expires_at=datetime.now(tz=UTC) + timedelta(seconds=max(expires_in, 0)),
    )


def _require_jira_client_id(settings: Settings) -> str:
    client_id = (settings.jira_oauth_client_id or "").strip()
    if not client_id:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Jira OAuth client credentials are not configured.",
        )
    return client_id


def _require_jira_client_secret(settings: Settings) -> str:
    client_secret = (settings.jira_oauth_client_secret or "").strip()
    if not client_secret:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Jira OAuth client credentials are not configured.",
        )
    return client_secret


def _require_state_signing_key(settings: Settings) -> str:
    signing_key = (settings.jira_oauth_state_secret or settings.auth_session_secret or "").strip()
    if not signing_key:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Jira OAuth state signing is not configured.",
        )
    return signing_key


def _base64url_encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _base64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(f"{value}{padding}".encode("ascii"))


__all__ = [
    "JIRA_ACCESSIBLE_RESOURCES_URL",
    "JIRA_OAUTH_SCOPES",
    "JIRA_REFRESH_TOKEN_CREDENTIAL_KIND",
    "JiraOAuthResource",
    "JiraOAuthTokenBundle",
    "build_jira_oauth_api_base_url",
    "build_jira_oauth_authorization_url",
    "exchange_jira_authorization_code",
    "refresh_jira_access_token",
    "resolve_jira_oauth_resource",
    "verify_jira_oauth_state",
]
