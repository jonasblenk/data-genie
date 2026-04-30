from __future__ import annotations

from typing import Any

from data_genie_plugin_base import NormalizedSourceDocument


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


def normalize_jira_issue(payload: dict[str, Any]) -> NormalizedSourceDocument:
    issue_key = sanitize_text_value(payload["key"])
    summary = sanitize_text_value(payload.get("summary") or issue_key)
    description = sanitize_text_value(payload.get("description") or "").strip()
    comments = payload.get("comments") or []
    labels = sanitize_string_list(payload.get("labels") or [])
    principal_ids = normalize_allowed_principal_ids(payload.get("allowed_principal_ids") or ())

    comment_lines = []
    for comment in comments:
        author = sanitize_text_value(comment.get("author") or "Unknown")
        body = sanitize_text_value(comment.get("body") or "").strip()
        if body:
            comment_lines.append(f"{author}: {body}")

    sections = [
        f"Issue: {issue_key}",
        f"Summary: {summary}",
    ]
    if description:
        sections.extend(["Description:", description])
    if comment_lines:
        sections.extend(["Comments:", *comment_lines])

    metadata = {
        "project_key": payload.get("project_key"),
        "issue_key": issue_key,
        "issue_type": payload.get("issue_type"),
        "status": payload.get("status"),
        "labels": labels,
        "comment_count": len(comment_lines),
    }
    jira_acl = payload.get("jira_acl")
    if isinstance(jira_acl, dict):
        metadata["jira_acl"] = jira_acl

    return NormalizedSourceDocument(
        connector_type="jira",
        external_id=issue_key,
        title=summary,
        text="\n\n".join(sections).strip(),
        source_url=sanitize_optional_text_value(payload.get("source_url")),
        mime_type="application/vnd.atlassian.jira.issue+json",
        updated_at=sanitize_optional_text_value(payload.get("updated_at")),
        allowed_principal_ids=principal_ids,
        metadata=metadata,
    )
