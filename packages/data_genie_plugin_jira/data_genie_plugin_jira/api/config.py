from __future__ import annotations

from fastapi import HTTPException, status

from data_genie_shared.config_refs import ConfigReferenceError, resolve_string_list_value, resolve_string_value


def validate_jira_connector_config(config_json: dict[str, object]) -> None:
    try:
        resolve_string_value(config_json.get("base_url"))
    except ConfigReferenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Jira connector base_url config is invalid.",
        ) from exc

    try:
        project_keys = resolve_string_list_value(config_json.get("project_keys"))
    except ConfigReferenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Jira connectors require at least one project key.",
        ) from exc

    if not project_keys:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Jira connectors require at least one project key.",
        )
