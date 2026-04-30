from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import ConnectorUserOAuthCredential
from data_genie_plugin_jira.api.oauth import JiraOAuthTokenBundle, refresh_jira_access_token

ACCESS_TOKEN_REFRESH_SKEW = timedelta(seconds=60)


def refresh_jira_user_oauth_credential(
    *,
    session: Session,
    credential: ConnectorUserOAuthCredential,
) -> JiraOAuthTokenBundle:
    now = datetime.now(tz=UTC)
    cached_access_token = (credential.access_token or "").strip()
    cached_access_token_expires_at = credential.access_token_expires_at
    if (
        cached_access_token
        and isinstance(cached_access_token_expires_at, datetime)
        and cached_access_token_expires_at > now + ACCESS_TOKEN_REFRESH_SKEW
    ):
        return JiraOAuthTokenBundle(
            refresh_token=(credential.refresh_token or "").strip(),
            access_token=cached_access_token,
            access_token_expires_at=cached_access_token_expires_at,
        )

    refresh_token = (credential.refresh_token or "").strip()
    if not refresh_token:
        raise HTTPException(status_code=409, detail="Jira user auth is missing a refresh token. Reconnect Jira.")

    token_bundle = refresh_jira_access_token(
        settings=get_settings(),
        refresh_token=refresh_token,
    )
    credential.status = "connected"
    credential.last_error = None
    credential.revoked_at = None
    credential.access_token = token_bundle.access_token
    credential.access_token_expires_at = token_bundle.access_token_expires_at
    if token_bundle.refresh_token and token_bundle.refresh_token != credential.refresh_token:
        credential.refresh_token = token_bundle.refresh_token
    credential.last_verified_at = now
    session.add(credential)
    return token_bundle
