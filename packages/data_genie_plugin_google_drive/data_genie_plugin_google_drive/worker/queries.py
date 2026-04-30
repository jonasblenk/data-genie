from __future__ import annotations

from typing import Any

from app.connectors.common import normalize_optional_string, read_error_response_detail, read_string_list_config

from data_genie_plugin_google_drive.worker.constants import (
    GOOGLE_DRIVE_CHANGE_FILE_FIELDS,
    GOOGLE_DRIVE_FILE_FIELDS,
    GOOGLE_DRIVE_LEGACY_CHANGE_FILE_FIELDS,
    GOOGLE_DRIVE_LEGACY_FILES_FIELDS,
    GOOGLE_DRIVE_PERMISSION_FIELDS,
    GOOGLE_DRIVE_QUERY_MODE_INLINE,
    GOOGLE_DRIVE_QUERY_MODE_NO_INLINE,
    GOOGLE_DRIVE_QUERY_MODE_SIMPLIFIED,
)


def should_retry_google_drive_invalid_value_query(response: Any) -> bool:
    actual_response = response.response if hasattr(response, "response") else response
    if actual_response.status_code != 400:
        return False
    detail = read_error_response_detail(actual_response)
    if detail is None:
        return False
    return detail.strip().lower() == "invalid value"


def infer_google_drive_query_mode(query: dict[str, object]) -> str:
    if query_uses_google_drive_inline_permissions(query):
        return GOOGLE_DRIVE_QUERY_MODE_INLINE
    simplified_query = simplify_google_drive_invalid_value_query(query)
    if simplified_query == query:
        return GOOGLE_DRIVE_QUERY_MODE_NO_INLINE
    return GOOGLE_DRIVE_QUERY_MODE_SIMPLIFIED


def apply_google_drive_query_mode(query: dict[str, object], query_mode: str) -> dict[str, object]:
    if query_mode == GOOGLE_DRIVE_QUERY_MODE_INLINE:
        return dict(query)
    if query_mode == GOOGLE_DRIVE_QUERY_MODE_NO_INLINE:
        return strip_google_drive_inline_permissions_query(query)
    if query_mode == GOOGLE_DRIVE_QUERY_MODE_SIMPLIFIED:
        return simplify_google_drive_invalid_value_query(strip_google_drive_inline_permissions_query(query))
    return dict(query)


def query_uses_google_drive_inline_permissions(query: dict[str, object]) -> bool:
    fields = query.get("fields")
    return isinstance(fields, str) and GOOGLE_DRIVE_PERMISSION_FIELDS in fields


def strip_google_drive_inline_permissions_query(query: dict[str, object]) -> dict[str, object]:
    fields = query.get("fields")
    if not isinstance(fields, str) or GOOGLE_DRIVE_PERMISSION_FIELDS not in fields:
        return dict(query)
    if fields.startswith("files(") and fields.endswith("),nextPageToken"):
        return {
            **query,
            "fields": GOOGLE_DRIVE_LEGACY_FILES_FIELDS,
        }
    if fields.startswith("changes(fileId,removed,file(") and fields.endswith(")),nextPageToken,newStartPageToken"):
        return {
            **query,
            "fields": (
                f"changes(fileId,removed,{GOOGLE_DRIVE_LEGACY_CHANGE_FILE_FIELDS}),nextPageToken,newStartPageToken"
            ),
        }
    return {
        **query,
        "fields": fields.replace(f",{GOOGLE_DRIVE_PERMISSION_FIELDS}", ""),
    }


def simplify_google_drive_invalid_value_query(query: dict[str, object]) -> dict[str, object]:
    simplified_query = dict(query)
    simplified_query.pop("orderBy", None)

    raw_filter = simplified_query.get("q")
    if isinstance(raw_filter, str):
        clauses = [clause.strip() for clause in raw_filter.split(" and ") if clause.strip()]
        filtered_clauses = [clause for clause in clauses if not clause.startswith("modifiedTime ")]
        if filtered_clauses:
            simplified_query["q"] = " and ".join(filtered_clauses)
        else:
            simplified_query.pop("q", None)

    return simplified_query


def summarize_google_drive_query_for_log(query: dict[str, object]) -> dict[str, object]:
    summary: dict[str, object] = {}
    for key, value in query.items():
        if key == "fields" and isinstance(value, str):
            summary[key] = value if len(value) <= 220 else value[:217] + "..."
            continue
        if key == "q" and isinstance(value, str):
            summary[key] = value if len(value) <= 220 else value[:217] + "..."
            continue
        summary[key] = value
    return summary


def build_google_drive_files_query(
    *,
    drive_id: str | None,
    query: str,
    page_size: int,
    page_token: str | None,
) -> dict[str, object]:
    base_query: dict[str, object] = {
        "supportsAllDrives": "true",
        "q": query,
        "orderBy": "modifiedTime",
        "pageSize": page_size,
        "pageToken": page_token,
        "fields": f"files({GOOGLE_DRIVE_FILE_FIELDS}),nextPageToken",
    }
    if drive_id is None:
        return base_query
    return {
        **base_query,
        "corpora": "drive",
        "driveId": drive_id,
        "includeItemsFromAllDrives": "true",
    }


def build_google_drive_folder_children_query(
    *,
    parent_folder_id: str | None,
    query: str,
    page_size: int,
    page_token: str | None,
) -> dict[str, object]:
    if parent_folder_id is None:
        raise ValueError("parent_folder_id is required for folder-scoped Google Drive listing queries.")
    return {
        "supportsAllDrives": "true",
        "includeItemsFromAllDrives": "true",
        "q": f"'{parent_folder_id}' in parents and {query}",
        "orderBy": "modifiedTime",
        "pageSize": page_size,
        "pageToken": page_token,
        "fields": f"files({GOOGLE_DRIVE_FILE_FIELDS}),nextPageToken",
    }


def build_google_drive_changes_query(
    *,
    drive_id: str | None,
    page_size: int,
    page_token: str,
) -> dict[str, object]:
    base_query: dict[str, object] = {
        "includeRemoved": "true",
        "pageSize": page_size,
        "pageToken": page_token,
        "spaces": "drive",
        "supportsAllDrives": "true",
        "fields": f"changes(fileId,removed,{GOOGLE_DRIVE_CHANGE_FILE_FIELDS}),nextPageToken,newStartPageToken",
    }
    if drive_id is None:
        return base_query
    return {
        **base_query,
        "driveId": drive_id,
        "includeItemsFromAllDrives": "true",
        "restrictToMyDrive": "false",
    }


def build_google_drive_start_page_token_query(*, drive_id: str | None) -> dict[str, object]:
    query: dict[str, object] = {"supportsAllDrives": "true"}
    if drive_id is not None:
        query["driveId"] = drive_id
    return query


def build_google_drive_change_cursor_state(
    *,
    start_page_token: str | None,
    drive_scope: str,
    drive_id: str | None,
    folder_ids: list[str],
) -> dict[str, object]:
    state: dict[str, object] = {
        "kind": "google_drive.change_token",
        "start_page_token": start_page_token,
        "folder_ids": folder_ids,
    }
    if drive_id:
        state["drive_id"] = drive_id
    if drive_scope != "shared_drive":
        state["drive_scope"] = drive_scope
    return state


def determine_google_drive_recovery_reason(
    *,
    cursor_state: dict[str, object] | None,
    configured_drive_id: str | None,
    resolved_drive_id: str | None,
    drive_scope: str,
    folder_ids: list[str],
) -> str | None:
    if not isinstance(cursor_state, dict):
        return None
    cursor_kind = normalize_optional_string(cursor_state.get("kind"))
    if cursor_kind not in {"google_drive.change_token", "google_drive.modified_time"}:
        return None
    cursor_folder_ids = read_string_list_config(cursor_state.get("folder_ids"))
    if cursor_folder_ids != folder_ids:
        return "scope_changed"
    cursor_drive_scope = normalize_optional_string(cursor_state.get("drive_scope")) or "shared_drive"
    if cursor_drive_scope != drive_scope:
        return "scope_changed"
    cursor_drive_id = normalize_optional_string(cursor_state.get("drive_id"))
    expected_drive_id = configured_drive_id or resolved_drive_id
    if cursor_drive_id != expected_drive_id:
        return "scope_changed"
    return None


def read_cursor_state_token(
    *,
    connector_type: str,
    cursor_key: str,
    cursor_token: str | None,
    cursor_state: dict[str, object] | None,
) -> str | None:
    if cursor_token:
        return cursor_token
    if isinstance(cursor_state, dict):
        kind = normalize_optional_string(cursor_state.get("kind"))
        expected_kind = f"{connector_type}.updated_at" if connector_type == "jira" else "google_drive.modified_time"
        state_token = normalize_optional_string(cursor_state.get(cursor_key))
        if kind == expected_kind and state_token:
            return state_token
    return cursor_token


def read_google_drive_change_token(cursor_state: dict[str, object] | None) -> str | None:
    if not isinstance(cursor_state, dict):
        return None
    kind = normalize_optional_string(cursor_state.get("kind"))
    if kind != "google_drive.change_token":
        return None
    return normalize_optional_string(cursor_state.get("start_page_token"))
