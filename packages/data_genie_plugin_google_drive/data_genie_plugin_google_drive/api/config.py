from __future__ import annotations

from fastapi import HTTPException, status

from data_genie_shared.config_refs import (
    ConfigReferenceError,
    parse_env_reference,
    resolve_string_list_value,
    resolve_string_value,
)
from data_genie_shared.parsing import read_string as _read_string


def resolve_google_drive_string_config_value(value: object, *, detail: str) -> str | None:
    try:
        return resolve_string_value(value)
    except ConfigReferenceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail) from exc


def resolve_google_drive_string_list_config_value(value: object, *, detail: str) -> list[str]:
    try:
        return resolve_string_list_value(value)
    except ConfigReferenceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail) from exc


def validate_google_drive_connector_config(config_json: dict[str, object]) -> None:
    delegated_user_email = resolve_google_drive_string_config_value(
        config_json.get("delegated_user_email"),
        detail="Google Drive connectors require delegated_user_email.",
    )
    if delegated_user_email is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google Drive connectors require delegated_user_email.",
        )


def read_google_drive_folder_ids(config_json: dict[str, object] | None) -> list[str]:
    if not isinstance(config_json, dict):
        return []
    return resolve_google_drive_string_list_config_value(
        config_json.get("folder_ids"),
        detail="Google Drive folder_ids config is invalid.",
    )


def normalize_google_drive_connector_config(config_json: dict[str, object]) -> dict[str, object]:
    next_config = dict(config_json)
    drive_id = _normalize_string_config_entry(
        next_config.get("drive_id"),
        detail="Google Drive drive_id config is invalid.",
    )
    delegated_user_email = _normalize_string_config_entry(
        next_config.get("delegated_user_email"),
        detail="Google Drive delegated_user_email config is invalid.",
    )
    folder_ids_value = _normalize_string_list_config_entry(
        next_config.get("folder_ids"),
        detail="Google Drive folder_ids config is invalid.",
    )
    if drive_id is None:
        next_config.pop("drive_id", None)
    else:
        next_config["drive_id"] = drive_id
    if delegated_user_email is None:
        next_config.pop("delegated_user_email", None)
    else:
        next_config["delegated_user_email"] = delegated_user_email
    if folder_ids_value is None:
        next_config.pop("folder_ids", None)
    else:
        next_config["folder_ids"] = folder_ids_value
    return next_config


def google_drive_scope_changed(
    current_config_json: dict[str, object] | None,
    next_config_json: dict[str, object] | None,
) -> bool:
    current_drive_id = resolve_google_drive_string_config_value(
        (current_config_json or {}).get("drive_id"),
        detail="Google Drive drive_id config is invalid.",
    )
    next_drive_id = resolve_google_drive_string_config_value(
        (next_config_json or {}).get("drive_id"),
        detail="Google Drive drive_id config is invalid.",
    )
    if current_drive_id != next_drive_id:
        return True
    current_delegated_user_email = resolve_google_drive_string_config_value(
        (current_config_json or {}).get("delegated_user_email"),
        detail="Google Drive delegated_user_email config is invalid.",
    )
    next_delegated_user_email = resolve_google_drive_string_config_value(
        (next_config_json or {}).get("delegated_user_email"),
        detail="Google Drive delegated_user_email config is invalid.",
    )
    if current_delegated_user_email != next_delegated_user_email:
        return True
    return read_google_drive_folder_ids(current_config_json) != read_google_drive_folder_ids(next_config_json)


def _normalize_string_config_entry(value: object, *, detail: str) -> str | None:
    normalized = _read_string(value)
    if normalized is None:
        return None
    if parse_env_reference(normalized):
        resolve_google_drive_string_config_value(normalized, detail=detail)
        return normalized
    return normalized


def _normalize_string_list_config_entry(value: object, *, detail: str) -> str | list[str] | None:
    env_reference = parse_env_reference(value)
    if env_reference:
        normalized = _read_string(value)
        resolve_google_drive_string_list_config_value(normalized, detail=detail)
        return normalized
    values = resolve_google_drive_string_list_config_value(value, detail=detail)
    if not values:
        return None
    return list(dict.fromkeys(values))



