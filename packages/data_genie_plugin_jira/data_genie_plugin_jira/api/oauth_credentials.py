from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import ConnectorCredential
from data_genie_plugin_jira.api.oauth import JiraOAuthTokenBundle, refresh_jira_access_token

ACCESS_TOKEN_REFRESH_SKEW = timedelta(seconds=60)


def refresh_jira_connector_credential(
    *,
    session: Session,
    credential: ConnectorCredential,
) -> JiraOAuthTokenBundle:
    now = datetime.now(tz=UTC)
    cached_access_token = (getattr(credential, "access_token", None) or "").strip()
    cached_access_token_expires_at = getattr(credential, "access_token_expires_at", None)
    if (
        cached_access_token
        and isinstance(cached_access_token_expires_at, datetime)
        and cached_access_token_expires_at > now + ACCESS_TOKEN_REFRESH_SKEW
    ):
        stored_value = getattr(credential, "value", None)
        secret_ref = getattr(credential, "env_ref", None)
        current_refresh_token = (
            stored_value if isinstance(stored_value, str) and stored_value.strip()
            else secret_ref if isinstance(secret_ref, str) and secret_ref.strip()
            else ""
        )
        return JiraOAuthTokenBundle(
            refresh_token=current_refresh_token,
            access_token=cached_access_token,
            access_token_expires_at=cached_access_token_expires_at,
        )

    stored_value = getattr(credential, "value", None)
    secret_ref = getattr(credential, "env_ref", None)
    current_refresh_token = (
        stored_value if isinstance(stored_value, str) and stored_value.strip()
        else secret_ref if isinstance(secret_ref, str) and secret_ref.strip()
        else ""
    )
    token_bundle = refresh_jira_access_token(
        settings=get_settings(),
        refresh_token=current_refresh_token,
    )
    credential.access_token = token_bundle.access_token
    credential.access_token_expires_at = token_bundle.access_token_expires_at
    if token_bundle.refresh_token and token_bundle.refresh_token != current_refresh_token:
        credential.env_ref = None
        credential.value = token_bundle.refresh_token
    credential.rotated_at = now
    session.add(credential)
    return token_bundle
