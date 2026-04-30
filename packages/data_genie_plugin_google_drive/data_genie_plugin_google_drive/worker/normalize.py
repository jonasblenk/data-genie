from __future__ import annotations

from typing import Any

from data_genie_plugin_base import NormalizedSourceDocument

GOOGLE_DRIVE_FOLDER_MIME_TYPE = "application/vnd.google-apps.folder"


def sanitize_text_value(value: object) -> str:
    return str(value).replace("\x00", "")


def sanitize_optional_text_value(value: object) -> str | None:
    if value is None:
        return None
    return sanitize_text_value(value)


def sanitize_string_list(values: list[object] | tuple[object, ...]) -> list[str]:
    return [sanitize_text_value(value) for value in values]


def normalize_allowed_principal_ids(principal_ids: list[object] | tuple[object, ...]) -> tuple[str, ...]:
    normalized_principal_ids: list[str] = []
    seen: set[str] = set()

    for principal_id in principal_ids:
        normalized_id = normalize_principal_id(principal_id)
        if not normalized_id or normalized_id in seen:
            continue

        seen.add(normalized_id)
        normalized_principal_ids.append(normalized_id)

    return tuple(normalized_principal_ids)


def normalize_principal_id(principal_id: object) -> str:
    normalized_id = sanitize_text_value(principal_id).strip()
    if not normalized_id:
        return ""
    if normalized_id.startswith("group:"):
        return normalized_id
    if normalized_id.startswith("user:"):
        user_id = normalized_id.removeprefix("user:").strip()
        return "" if not user_id else f"user:{user_id}"
    return f"user:{normalized_id}"


def should_persist_google_drive_payload(payload: dict[str, Any]) -> bool:
    mime_type = sanitize_optional_text_value(payload.get("mime_type"))
    return mime_type != GOOGLE_DRIVE_FOLDER_MIME_TYPE


def normalize_google_drive_file(payload: dict[str, Any]) -> NormalizedSourceDocument:
    file_id = sanitize_text_value(payload["id"])
    title = sanitize_text_value(payload.get("name") or file_id)
    principal_ids = normalize_allowed_principal_ids(payload.get("allowed_principal_ids") or ())
    text_content = sanitize_text_value(payload.get("text_content") or "").strip()
    owners = sanitize_string_list(payload.get("owners") or [])
    path = sanitize_string_list(payload.get("path") or [])
    scoped_folder_ids = sanitize_string_list(payload.get("scoped_folder_ids") or [])

    sections = [f"Document: {title}"]
    if path:
        sections.append(f"Path: {' / '.join(path)}")
    if owners:
        sections.append(f"Owners: {', '.join(owners)}")
    if text_content:
        sections.extend(["Content:", text_content])

    metadata = {
        "drive_id": sanitize_optional_text_value(payload.get("drive_id")),
        "path": path,
        "path_text": " / ".join(path) if path else None,
        "parent_ids": sanitize_string_list(payload.get("parent_ids") or []),
        "owners": owners,
        "web_view_link": sanitize_optional_text_value(payload.get("web_view_link")),
        "mime_type": sanitize_optional_text_value(payload.get("mime_type")),
        "scoped_folder_ids": scoped_folder_ids,
        "primary_scope_folder_id": scoped_folder_ids[0] if scoped_folder_ids else None,
        "scope_version": payload.get("scope_version"),
    }

    return NormalizedSourceDocument(
        connector_type="google_drive",
        external_id=file_id,
        title=title,
        text="\n\n".join(sections).strip(),
        source_url=sanitize_optional_text_value(payload.get("web_view_link")),
        mime_type=sanitize_optional_text_value(payload.get("mime_type")),
        updated_at=sanitize_optional_text_value(payload.get("updated_at")),
        allowed_principal_ids=principal_ids,
        metadata=metadata,
    )
