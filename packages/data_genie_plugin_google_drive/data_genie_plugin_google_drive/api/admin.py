from __future__ import annotations

import json
from datetime import UTC, datetime
from socket import timeout as SocketTimeout
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from uuid import UUID

import jwt
from fastapi import HTTPException, status

from app.approvals.secrets import EnvironmentSecretResolver
from data_genie_plugin_base import CurrentActor
from app.auth.service import ensure_actor_persisted
from app.config import get_settings
from app.db.models import AuditActorType, AuditEvent
from data_genie_shared.parsing import read_string as _read_string
from data_genie_plugin_google_drive.api.config import (
    normalize_google_drive_connector_config,
    read_google_drive_folder_ids,
)
from data_genie_plugin_google_drive.api.oauth import refresh_google_drive_access_token
from data_genie_plugin_google_drive.shared.credentials import decode_service_account_secret, require_service_account_field


def add_google_drive_folder(
    *,
    service,
    connector_id: UUID,
    folder_id: str,
    actor: CurrentActor,
    request_id: str,
) -> dict[str, object]:
    connector = service._get_connector_model(connector_id)
    if connector.connector_type != "google_drive":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only Google Drive connectors support folder management.")

    actor = ensure_actor_persisted(service.session, actor)
    normalized_folder_id = _require_non_empty_text(folder_id, field_name="folder_id")
    current_config = normalize_google_drive_connector_config(dict(connector.config_json or {}))
    folder_ids = read_google_drive_folder_ids(current_config)
    if normalized_folder_id in folder_ids:
        return {"connector": service._serialize_connector(connector), "sync_job": None}

    updated_config = preserve_google_drive_sync_state_for_scope_change(
        current_config_json=current_config,
        next_config_json=normalize_google_drive_connector_config(
            {
                **current_config,
                "folder_ids": [*folder_ids, normalized_folder_id],
            }
        ),
    )
    connector.config_json = updated_config
    service.session.add(
        AuditEvent(
            event_name="connector.google_drive_folder_added",
            actor_type=AuditActorType.USER,
            actor_id=actor.email,
            request_id=request_id,
            target_type="connector",
            target_id=str(connector.id),
            metadata_json={"folder_id": normalized_folder_id},
        )
    )
    service.session.commit()
    service.session.refresh(connector)
    return {"connector": service._serialize_connector(connector), "sync_job": None}


def list_google_drive_folders(*, service, connector_id: UUID) -> list[dict[str, object]]:
    connector = service._get_connector_model(connector_id)
    if connector.connector_type != "google_drive":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only Google Drive connectors support folder management.")

    folder_ids = read_google_drive_folder_ids(dict(connector.config_json or {}))
    if not folder_ids:
        return []

    credential = service._get_connector_credential_model(connector.id)
    if credential is None:
        return [{"folder_id": folder_id, "name": None, "web_view_link": None, "drive_id": None} for folder_id in folder_ids]

    access_token = resolve_google_drive_access_token(connector=connector, credential=credential)
    return [fetch_google_drive_folder_summary(folder_id=folder_id, access_token=access_token) for folder_id in folder_ids]


def remove_google_drive_folder(
    *,
    service,
    connector_id: UUID,
    folder_id: str,
    actor: CurrentActor,
    request_id: str,
) -> dict[str, object]:
    connector = service._get_connector_model(connector_id)
    if connector.connector_type != "google_drive":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only Google Drive connectors support folder management.")

    actor = ensure_actor_persisted(service.session, actor)
    normalized_folder_id = _require_non_empty_text(folder_id, field_name="folder_id")
    current_config = normalize_google_drive_connector_config(dict(connector.config_json or {}))
    folder_ids = read_google_drive_folder_ids(current_config)
    if normalized_folder_id not in folder_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Google Drive folder is not configured on this connector.")

    next_folder_ids = [configured_folder_id for configured_folder_id in folder_ids if configured_folder_id != normalized_folder_id]
    if not next_folder_ids and _read_string(current_config.get("drive_id")) is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google Drive connectors must keep either a shared drive ID or at least one folder.",
        )

    connector.config_json = preserve_google_drive_sync_state_for_scope_change(
        current_config_json=current_config,
        next_config_json=normalize_google_drive_connector_config({**current_config, "folder_ids": next_folder_ids}),
    )
    sync_job = service._enqueue_sync_job(
        connector=connector,
        cursor_token=None,
        full_sync=True,
        actor=actor,
        request_id=request_id,
        trigger="google_drive_folder_removed",
        extra_stats={"target_folder_id": normalized_folder_id},
    )
    service.session.add(
        AuditEvent(
            event_name="connector.google_drive_folder_removed",
            actor_type=AuditActorType.USER,
            actor_id=actor.email,
            request_id=request_id,
            target_type="connector",
            target_id=str(connector.id),
            metadata_json={"folder_id": normalized_folder_id, "cleanup_sync_job_id": str(sync_job.id)},
        )
    )
    service.session.commit()
    service.session.refresh(connector)
    service.session.refresh(sync_job)
    return {
        "connector": service._serialize_connector(connector),
        "sync_job": service._serialize_sync_job(sync_job),
    }


def enqueue_google_drive_folder_sync(
    *,
    service,
    connector_id: UUID,
    folder_id: str,
    actor: CurrentActor,
    request_id: str,
) -> dict[str, object]:
    connector = service._get_connector_model(connector_id)
    if connector.connector_type != "google_drive":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only Google Drive connectors support folder sync actions.")
    normalized_folder_id = _require_non_empty_text(folder_id, field_name="folder_id")
    configured_folder_ids = read_google_drive_folder_ids(connector.config_json)
    if normalized_folder_id not in configured_folder_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Google Drive folder is not configured on this connector.")
    return service.enqueue_sync(
        connector_id=connector_id,
        cursor_token=None,
        full_sync=False,
        actor=actor,
        request_id=request_id,
        trigger="google_drive_folder_manual_sync",
        extra_stats={"target_folder_id": normalized_folder_id},
    )


def preserve_google_drive_sync_state_for_scope_change(
    *,
    current_config_json: dict[str, object] | None,
    next_config_json: dict[str, object],
) -> dict[str, object]:
    next_config = dict(next_config_json)
    current_sync_state = (current_config_json or {}).get("sync_state")
    if not isinstance(current_sync_state, dict):
        next_config.pop("sync_state", None)
        return next_config
    next_sync_state = dict(current_sync_state)
    google_drive_sync_state = dict(next_sync_state.get("google_drive") or {})
    current_scope_version = google_drive_sync_state.get("scope_version")
    scope_version = current_scope_version if isinstance(current_scope_version, int) and current_scope_version > 0 else 1
    next_folder_ids = read_google_drive_folder_ids(next_config_json)
    existing_folder_cursors = google_drive_sync_state.get("folder_cursors")
    next_folder_cursors: dict[str, object] = {}
    if isinstance(existing_folder_cursors, dict):
        for folder_id in next_folder_ids:
            current_folder_cursor = existing_folder_cursors.get(folder_id)
            if isinstance(current_folder_cursor, dict):
                next_folder_cursors[folder_id] = {
                    **current_folder_cursor,
                    "scope_version": scope_version + 1,
                }
                continue
            next_folder_cursors[folder_id] = {
                "cursor_token": None,
                "source_cursor": None,
                "updated_at": None,
                "last_sync_mode": "never",
                "origin": "none",
                "status": "needs_backfill",
                "scope_version": scope_version + 1,
            }
    elif next_folder_ids:
        next_folder_cursors = {
            folder_id: {
                "cursor_token": None,
                "source_cursor": None,
                "updated_at": None,
                "last_sync_mode": "never",
                "origin": "none",
                "status": "needs_backfill",
                "scope_version": scope_version + 1,
            }
            for folder_id in next_folder_ids
        }
    google_drive_sync_state["scope_version"] = scope_version + 1
    google_drive_sync_state["folder_cursors"] = next_folder_cursors
    next_sync_state["google_drive"] = google_drive_sync_state
    next_config["sync_state"] = next_sync_state
    return next_config


def resolve_google_drive_access_token(*, connector, credential) -> str:
    if credential.auth_kind == "oauth_refresh_token":
        token_bundle = refresh_google_drive_access_token(
            settings=get_settings(),
            refresh_token=_require_connector_credential_value(credential),
        )
        return token_bundle.access_token

    secret_value = _require_connector_credential_value(credential)
    if credential.auth_kind != "service_account":
        return secret_value

    service_account_payload = decode_service_account_secret(
        secret_value,
        invalid_json_message="Google Drive service account secret must contain valid JSON.",
        invalid_type_message="Google Drive service account secret must decode to a JSON object.",
        exception_factory=_google_drive_bad_request,
    )
    token_url = _read_string(service_account_payload.get("token_uri")) or "https://oauth2.googleapis.com/token"
    client_email = require_service_account_field(
        service_account_payload,
        "client_email",
        normalize_string=_read_string,
        missing_field_message="Google Drive service account secret is missing {key}.",
        exception_factory=_google_drive_bad_request,
    )
    private_key = require_service_account_field(
        service_account_payload,
        "private_key",
        normalize_string=_read_string,
        missing_field_message="Google Drive service account secret is missing {key}.",
        exception_factory=_google_drive_bad_request,
    )
    delegated_user_email = _read_string((connector.config_json or {}).get("delegated_user_email"))
    if delegated_user_email is None:
        raise _google_drive_bad_request("Google Drive connectors require delegated_user_email.")
    issued_at = int(datetime.now(tz=UTC).timestamp())
    claims: dict[str, object] = {
        "iss": client_email,
        "scope": " ".join(
            [
                "https://www.googleapis.com/auth/drive.readonly",
                "https://www.googleapis.com/auth/spreadsheets.readonly",
            ]
        ),
        "aud": token_url,
        "iat": issued_at,
        "exp": issued_at + 3600,
        "sub": delegated_user_email,
    }

    assertion = jwt.encode(claims, private_key, algorithm="RS256")
    request = Request(
        url=token_url,
        method="POST",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
        data=urlencode(
            {
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": assertion,
            }
        ).encode("utf-8"),
    )
    try:
        with urlopen(request, timeout=get_settings().worker_request_timeout_seconds) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Google service account token exchange failed: {_read_http_error_detail(exc)}",
        ) from exc
    except (URLError, TimeoutError, SocketTimeout) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Google service account token exchange could not reach Google APIs.",
        ) from exc

    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Google service account token exchange returned an invalid response.",
        )

    access_token = _read_string(payload.get("access_token"))
    if access_token is None:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Google service account token exchange did not return an access token.",
        )
    return access_token


def fetch_google_drive_folder_summary(*, folder_id: str, access_token: str) -> dict[str, object]:
    request = Request(
        url=(
            f"https://www.googleapis.com/drive/v3/files/{quote(folder_id)}"
            "?fields=id,name,webViewLink,driveId&supportsAllDrives=true"
        ),
        method="GET",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        },
    )
    try:
        with urlopen(request, timeout=get_settings().worker_request_timeout_seconds) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError:
        payload = None
    except (URLError, TimeoutError, SocketTimeout):
        payload = None

    if not isinstance(payload, dict):
        return {"folder_id": folder_id, "name": None, "web_view_link": None, "drive_id": None}

    return {
        "folder_id": folder_id,
        "name": _read_string(payload.get("name")),
        "web_view_link": _read_string(payload.get("webViewLink")),
        "drive_id": _read_string(payload.get("driveId")),
    }


def _require_connector_credential_value(credential) -> str:
    value = _read_string(getattr(credential, "value", None))
    if value is not None:
        return value
    env_ref = _read_string(getattr(credential, "env_ref", None))
    if env_ref is not None:
        return EnvironmentSecretResolver().resolve(env_ref)
    raise _google_drive_bad_request("Connector credential is missing a usable value.")


def _google_drive_bad_request(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def _read_http_error_detail(exc: HTTPError) -> str:
    try:
        body = exc.read().decode("utf-8", errors="ignore")
    except Exception:
        body = ""
    body = body.strip()
    return body or f"HTTP {exc.code}"


def _require_non_empty_text(value: str, *, field_name: str) -> str:
    normalized = _read_string(value)
    if normalized is not None:
        return normalized
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"{field_name} is required.",
    )
