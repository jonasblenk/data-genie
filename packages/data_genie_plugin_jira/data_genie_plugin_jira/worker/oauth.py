from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from fastapi import HTTPException, status

from app.config import Settings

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


def refresh_jira_access_token(
    *,
    settings: Settings,
    refresh_token: str,
) -> JiraOAuthTokenBundle:
    client_id = (settings.jira_oauth_client_id or "").strip()
    client_secret = (settings.jira_oauth_client_secret or "").strip()
    if not client_id or not client_secret:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Jira OAuth client credentials are not configured.",
        )

    try:
        response = httpx.post(
            settings.jira_oauth_token_url,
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
            detail="Jira OAuth token refresh failed.",
        ) from exc

    if not response.is_success:
        detail = "Jira OAuth token refresh failed."
        try:
            payload = response.json()
        except ValueError:
            payload = None

        if isinstance(payload, dict):
            error = payload.get("error")
            error_description = payload.get("error_description")
            if isinstance(error_description, str) and error_description.strip():
                detail = f"Jira OAuth token refresh failed: {error_description.strip()}"
            elif isinstance(error, str) and error.strip():
                detail = f"Jira OAuth token refresh failed: {error.strip()}"

        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=detail)

    payload = response.json()
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Jira OAuth token refresh returned an invalid response.",
        )

    access_token = payload.get("access_token")
    expires_in = payload.get("expires_in")
    next_refresh_token = payload.get("refresh_token")
    if not isinstance(access_token, str) or not access_token.strip():
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Jira OAuth token refresh did not return a usable access token.",
        )
    if not isinstance(expires_in, int):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Jira OAuth token refresh did not return a usable token expiry.",
        )

    return JiraOAuthTokenBundle(
        refresh_token=next_refresh_token.strip() if isinstance(next_refresh_token, str) and next_refresh_token.strip() else refresh_token,
        access_token=access_token.strip(),
        access_token_expires_at=datetime.now(tz=UTC) + timedelta(seconds=max(expires_in, 0)),
    )


def resolve_jira_oauth_resource(*, access_token: str, base_url: str) -> JiraOAuthResource:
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