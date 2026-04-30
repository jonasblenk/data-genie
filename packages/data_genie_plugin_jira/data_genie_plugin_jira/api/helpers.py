from __future__ import annotations

import json
from datetime import datetime
from socket import timeout as SocketTimeout
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import delete

from app.config import get_settings
from app.db.models import (
    Connector,
    ConnectorActorIdentity,
    ConnectorActorIdentityKind,
    ConnectorActorPrincipal,
    ConnectorActorPrincipalKind,
    ConnectorCredential,
    ConnectorStatus,
    ConnectorUserOAuthCredential,
)
from data_genie_shared.config_refs import ConfigReferenceError, resolve_string_value
from data_genie_plugin_jira.api.oauth import JIRA_REFRESH_TOKEN_CREDENTIAL_KIND, build_jira_oauth_api_base_url
from data_genie_plugin_jira.api.oauth_credentials import refresh_jira_connector_credential
from data_genie_plugin_jira.api.user_oauth_credentials import refresh_jira_user_oauth_credential


def serialize_user_plugin_connection(*, service, connector: Connector, actor) -> dict[str, object]:
    from data_genie_plugin_base.api_runtime import get_plugin_registry

    credential = None
    if actor.user_id is not None:
        credential = service._get_user_oauth_credential_model_by_provider(connector_id=connector.id, user_id=actor.user_id, provider="jira")
    workspace_connector_ready = is_workspace_jira_connector_ready(service=service, connector=connector)
    user_auth_status = "missing" if credential is None else credential.status
    user_auth_ready = workspace_connector_ready and credential is not None and credential.status == "connected"
    plugin_metadata = get_plugin_registry().get_by_connector_type(connector.connector_type).metadata
    return {
        "plugin_id": plugin_metadata.plugin_id,
        "plugin_label": plugin_metadata.label,
        "connector_id": connector.id,
        "connector_name": connector.name,
        "connector_status": connector.status,
        "workspace_connector_ready": workspace_connector_ready,
        "user_auth_ready": user_auth_ready,
        "user_auth_status": user_auth_status,
        "external_account_display_name": None if credential is None else credential.display_name,
        "external_account_email": None if credential is None else credential.email,
        "external_account_id": None if credential is None else credential.external_account_id,
        "last_verified_at": None if credential is None else credential.last_verified_at,
    }


def is_workspace_jira_connector_ready(*, service, connector: Connector) -> bool:
    if connector.connector_type != "jira":
        return False
    return connector.status == ConnectorStatus.ACTIVE and service._get_connector_credential_model(connector.id) is not None


def resolve_jira_access_token_and_api_base_url(
    *,
    service,
    connector: Connector,
    credential: ConnectorCredential,
) -> tuple[str, str]:
    base_url = require_connector_string_config(
        connector.config_json,
        "base_url",
        detail="Jira connector is missing base_url config.",
    )
    if base_url is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Jira connector is missing base_url config.")
    if credential.auth_kind == JIRA_REFRESH_TOKEN_CREDENTIAL_KIND:
        token_bundle = refresh_jira_connector_credential(session=service.session, credential=credential)
        access_token = token_bundle.access_token
        return access_token, build_jira_oauth_api_base_url(access_token=access_token, base_url=base_url)
    access_token = require_connector_credential_value(credential)
    return access_token, base_url


def jira_probe_get(
    *,
    api_base_url: str,
    access_token: str,
    path: str | None,
    accept_404: bool = False,
    urlopen_fn=urlopen,
    timeout_seconds: float | None = None,
) -> bool:
    if path is None:
        return False
    request = Request(
        url=f"{api_base_url}{path}",
        method="GET",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        },
    )
    try:
        with urlopen_fn(request, timeout=(get_settings().worker_request_timeout_seconds if timeout_seconds is None else timeout_seconds)) as response:
            return 200 <= response.status < 300
    except HTTPError as exc:
        if accept_404 and exc.code == 404:
            return True
        if exc.code in {401, 403, 404}:
            return False
        return False
    except (URLError, TimeoutError, SocketTimeout):
        return False


def find_jira_user_by_email(
    *,
    api_base_url: str,
    access_token: str,
    email: str,
    urlopen_fn=urlopen,
    timeout_seconds: float | None = None,
) -> dict[str, object] | None:
    request = Request(
        url=f"{api_base_url}/rest/api/3/user/search?query={quote(email)}",
        method="GET",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        },
    )
    try:
        with urlopen_fn(request, timeout=(get_settings().worker_request_timeout_seconds if timeout_seconds is None else timeout_seconds)) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise build_jira_http_error(exc, default_detail="Jira identity lookup failed.") from exc
    except (URLError, TimeoutError, SocketTimeout, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Jira identity lookup failed.") from exc

    if not isinstance(payload, list):
        return None
    normalized_email = email.strip().lower()
    for item in payload:
        if not isinstance(item, dict):
            continue
        item_email = service_read_string(item.get("emailAddress"))
        if item_email and item_email.lower() == normalized_email:
            return item
    return None


def get_jira_current_user(
    *,
    api_base_url: str,
    access_token: str,
    urlopen_fn=urlopen,
    timeout_seconds: float | None = None,
) -> dict[str, object]:
    request = Request(
        url=f"{api_base_url}/rest/api/3/myself",
        method="GET",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        },
    )
    try:
        with urlopen_fn(request, timeout=(get_settings().worker_request_timeout_seconds if timeout_seconds is None else timeout_seconds)) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise build_jira_http_error(exc, default_detail="Jira current user lookup failed.") from exc
    except (URLError, TimeoutError, SocketTimeout, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Jira current user lookup failed.") from exc
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Jira current user lookup returned an invalid response.",
        )
    return payload


def upsert_jira_actor_identity_from_user_profile(
    *,
    service,
    connector: Connector,
    user_id: UUID,
    jira_user: dict[str, object],
    api_base_url: str,
    access_token: str,
    now: datetime,
) -> None:
    account_id = require_string(jira_user, "accountId")
    display_name = service_read_string(jira_user.get("displayName"))
    external_email = service_read_string(jira_user.get("emailAddress"))
    identity = service._get_connector_actor_identity_model(
        connector_id=connector.id,
        user_id=user_id,
    )
    metadata_json = {"lookup_strategy": "jira_myself"}
    if identity is None:
        identity = ConnectorActorIdentity(
            connector_id=connector.id,
            user_id=user_id,
            identity_kind=ConnectorActorIdentityKind.JIRA_ACCOUNT,
            external_user_id=account_id,
            external_email=external_email,
            display_name=display_name,
            metadata_json=metadata_json,
            last_verified_at=now,
        )
        service.session.add(identity)
        service.session.flush()
    else:
        identity.external_user_id = account_id
        identity.external_email = external_email
        identity.display_name = display_name
        identity.metadata_json = metadata_json
        identity.last_verified_at = now

    group_principals = list_jira_user_groups(
        api_base_url=api_base_url,
        access_token=access_token,
        account_id=account_id,
    )
    service.session.execute(
        delete(ConnectorActorPrincipal).where(
            ConnectorActorPrincipal.connector_actor_identity_id == identity.id,
        )
    )
    for group in group_principals:
        service.session.add(
            ConnectorActorPrincipal(
                connector_actor_identity_id=identity.id,
                principal_kind=ConnectorActorPrincipalKind.JIRA_GROUP,
                external_principal_id=require_string(group, "groupId"),
                display_name=service_read_string(group.get("name")),
                metadata_json={},
                last_verified_at=now,
            )
        )


def list_jira_user_groups(
    *,
    api_base_url: str,
    access_token: str,
    account_id: str,
    urlopen_fn=urlopen,
    timeout_seconds: float | None = None,
) -> list[dict[str, object]]:
    request = Request(
        url=f"{api_base_url}/rest/api/3/user/groups?accountId={quote(account_id)}",
        method="GET",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        },
    )
    try:
        with urlopen_fn(request, timeout=(get_settings().worker_request_timeout_seconds if timeout_seconds is None else timeout_seconds)) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise build_jira_http_error(exc, default_detail="Jira group lookup failed.") from exc
    except (URLError, TimeoutError, SocketTimeout, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Jira group lookup failed.") from exc

    if not isinstance(payload, list):
        return []
    groups: list[dict[str, object]] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        group_id = service_read_string(item.get("groupId"))
        if group_id is None:
            continue
        groups.append(
            {
                "groupId": group_id,
                "name": service_read_string(item.get("name")),
            }
        )
    return groups


def build_jira_http_error(exc: HTTPError, *, default_detail: str) -> HTTPException:
    response_body = ""
    try:
        raw_body = exc.read()
    except Exception:
        raw_body = b""
    if isinstance(raw_body, bytes) and raw_body:
        response_body = raw_body.decode("utf-8", errors="replace").strip()
    detail = f"{default_detail} Jira responded with HTTP {exc.code}."
    if response_body:
        detail = f"{detail} Response body: {response_body[:1000]}"
    return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=detail)


def service_read_string(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def require_string(payload: dict[str, object], key: str) -> str:
    value = payload.get(key)
    if isinstance(value, str) and value.strip():
        return value.strip()
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Expected non-empty string for {key}.")


def require_connector_string_config(
    config_json: object,
    key: str,
    *,
    detail: str,
) -> str | None:
    if not isinstance(config_json, dict):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)
    value = config_json.get(key)
    try:
        resolved_value = resolve_string_value(value)
    except ConfigReferenceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail) from exc
    if resolved_value is not None:
        return resolved_value
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def require_connector_credential_value(credential: ConnectorCredential) -> str:
    value = credential.value
    if isinstance(value, str) and value.strip():
        return value.strip()
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Connector credential value is required.")
