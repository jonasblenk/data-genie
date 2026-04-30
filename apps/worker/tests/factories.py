from __future__ import annotations

from io import BytesIO
import uuid
from typing import TYPE_CHECKING, cast
from xml.sax.saxutils import escape as xml_escape
from zipfile import ZipFile

if TYPE_CHECKING:
    from app.ingestion import ChunkCandidate
    from app.repository import ConnectorRecord, PersistedSourceDocument, SyncJobRecord
    from tests.in_memory_repository import InMemorySyncRepository


def drive_name(name: str = "Platform Shared Drive") -> dict[str, object]:
    return {"name": name}


def drive_file(
    *,
    file_id: str,
    name: str,
    mime_type: str = "application/vnd.google-apps.document",
    modified_time: str = "2026-03-19T14:30:00Z",
    web_view_link: str | None = None,
    drive_id: str = "drive-001",
    parents: list[str] | None = None,
    owners: list[dict[str, object]] | None = None,
    permissions: list[dict[str, object]] | None = None,
    size: str | None = None,
    quota_bytes_used: str | None = None,
) -> dict[str, object]:
    result: dict[str, object] = {
        "id": file_id,
        "name": name,
        "mimeType": mime_type,
        "modifiedTime": modified_time,
        "driveId": drive_id,
    }
    if web_view_link is not None:
        result["webViewLink"] = web_view_link
    if parents is not None:
        result["parents"] = parents
    if owners is not None:
        result["owners"] = owners
    if permissions is not None:
        result["permissions"] = permissions
    if size is not None:
        result["size"] = size
    if quota_bytes_used is not None:
        result["quotaBytesUsed"] = quota_bytes_used
    return result


def drive_permission(
    *,
    type_: str,
    email_address: str | None = None,
    domain: str | None = None,
    role: str = "reader",
    deleted: bool = False,
    inherited: bool | None = None,
    inherited_from: str | None = None,
    permission_type: str | None = None,
    permission_role: str | None = None,
) -> dict[str, object]:
    result: dict[str, object] = {"type": type_, "role": role, "deleted": deleted}
    if email_address is not None:
        result["emailAddress"] = email_address
    if domain is not None:
        result["domain"] = domain
    if inherited is not None:
        result["permissionDetails"] = {
            "inherited": inherited,
            "inheritedFrom": inherited_from,
            "permissionType": permission_type or type_,
            "role": permission_role or role,
        }
    return result


def drive_permissions(*entries: dict[str, object]) -> dict[str, object]:
    return {"permissions": list(entries)}


def drive_folder(*, folder_id: str, name: str) -> dict[str, object]:
    return {
        "id": folder_id,
        "name": name,
        "mimeType": "application/vnd.google-apps.folder",
    }


def drive_file_list(*files: dict[str, object], next_page_token: str | None = None) -> dict[str, object]:
    result: dict[str, object] = {"files": list(files)}
    if next_page_token is not None:
        result["nextPageToken"] = next_page_token
    return result


def jira_issue(
    *,
    issue_id: str,
    key: str,
    summary: str = "",
    description: dict[str, object] | None = None,
    comments: list[dict[str, object]] | None = None,
    labels: list[str] | None = None,
    status: str = "In Progress",
    issue_type: str = "Task",
    project_key: str = "PLAT",
    reporter_account_id: str = "acct-1",
    reporter_display_name: str = "Alex Example",
    reporter_email_address: str | None = None,
    assignee_account_id: str | None = None,
    assignee_display_name: str | None = None,
    assignee_email_address: str | None = None,
    security: dict[str, object] | None = None,
    updated: str = "2026-03-19T14:30:00Z",
) -> dict[str, object]:
    result: dict[str, object] = {
        "id": issue_id,
        "key": key,
        "fields": {
            "summary": summary,
            "comment": {"comments": comments or []},
            "labels": labels or [],
            "status": {"name": status},
            "issuetype": {"name": issue_type},
            "project": {"key": project_key},
            "reporter": {
                "accountId": reporter_account_id,
                "displayName": reporter_display_name,
            },
            "updated": updated,
        },
    }
    fields = cast(dict[str, object], result["fields"])
    if description is not None:
        fields["description"] = description
    reporter = cast(dict[str, object], fields["reporter"])
    if reporter_email_address is not None:
        reporter["emailAddress"] = reporter_email_address
    if assignee_account_id is not None:
        fields["assignee"] = {
            "accountId": assignee_account_id,
            "displayName": assignee_display_name or assignee_account_id,
        }
    assignee = cast(dict[str, object] | None, fields.get("assignee"))
    if assignee_email_address is not None:
        if assignee is None:
            assignee = {
                "accountId": assignee_account_id or "",
                "displayName": assignee_display_name or assignee_account_id or "",
            }
            fields["assignee"] = assignee
        assignee["emailAddress"] = assignee_email_address
    if security is not None:
        fields["security"] = security
    return result


def jira_issue_list(
    *issues: dict[str, object],
    is_last: bool = True,
    next_page_token: str | None = None,
    total: int | None = None,
) -> dict[str, object]:
    result: dict[str, object] = {"issues": list(issues), "isLast": is_last}
    if next_page_token is not None:
        result["nextPageToken"] = next_page_token
    if total is not None:
        result["total"] = total
    return result


def jira_project_permission(
    *,
    permission: str = "BROWSE_PROJECTS",
    holder_type: str,
    parameter: str | None = None,
    value: str | None = None,
) -> dict[str, object]:
    holder: dict[str, object] = {"type": holder_type}
    if parameter is not None:
        holder["parameter"] = parameter
    if value is not None:
        holder["value"] = value
    return {"permission": permission, "holder": holder}


def jira_project_permissions(*entries: dict[str, object]) -> dict[str, object]:
    return {"permissions": list(entries)}


def jira_user(
    *,
    account_id: str,
    email_address: str | None = None,
    display_name: str | None = None,
) -> dict[str, object]:
    result: dict[str, object] = {"accountId": account_id}
    if email_address is not None:
        result["emailAddress"] = email_address
    if display_name is not None:
        result["displayName"] = display_name
    return result


def jira_user_list(
    *users: dict[str, object],
    is_last: bool = True,
    max_results: int = 50,
    start_at: int = 0,
) -> dict[str, object]:
    return {
        "isLast": is_last,
        "maxResults": max_results,
        "startAt": start_at,
        "values": list(users),
    }


def jira_actor_user(*, account_id: str) -> dict[str, object]:
    return {"actorUser": {"accountId": account_id}}


def jira_actor_group(*, group_id: str, name: str) -> dict[str, object]:
    return {"actorGroup": {"groupId": group_id, "name": name}}


def jira_actors(*entries: dict[str, object]) -> dict[str, object]:
    return {"actors": list(entries)}


def jira_group_detail(*, group_id: str, name: str) -> dict[str, object]:
    return {"groupId": group_id, "name": name}


def jira_group_details(*entries: dict[str, object]) -> dict[str, object]:
    return {"groupDetails": list(entries)}


def drive_change(
    *,
    file_id: str,
    removed: bool = False,
    file: dict[str, object] | None = None,
) -> dict[str, object]:
    result: dict[str, object] = {"fileId": file_id, "removed": removed}
    if file is not None:
        result["file"] = file
    return result


def drive_changes_list(
    *changes: dict[str, object],
    new_start_page_token: str,
) -> dict[str, object]:
    return {"changes": list(changes), "newStartPageToken": new_start_page_token}


def sheets_properties(*, title: str, index: int = 0) -> dict[str, object]:
    return {"properties": {"title": title, "index": index}}


def sheets_list(*entries: dict[str, object]) -> dict[str, object]:
    return {"sheets": list(entries)}


def sheets_value_range(*, range_: str, rows: list[list[object]]) -> dict[str, object]:
    return {"range": range_, "values": rows}


def sheets_value_ranges(*entries: dict[str, object]) -> dict[str, object]:
    return {"valueRanges": list(entries)}


def adf_doc(text: str) -> dict[str, object]:
    return {
        "type": "doc",
        "version": 1,
        "content": [
            {
                "type": "paragraph",
                "content": [{"type": "text", "text": text}],
            }
        ],
    }


def build_jira_connector(
    *,
    name: str = "Platform Jira",
    base_url: str = "https://jira.example.com",
    project_keys: list[str] | None = None,
    connector_id: uuid.UUID | None = None,
    status: str = "active",
    auth_kind: str = "oauth",
    secret_ref: str = "env:JIRA_TOKEN",
    credential_value: str | None = None,
    extra_config: dict[str, object] | None = None,
) -> "ConnectorRecord":
    from app.repository import ConnectorRecord

    config_json: dict[str, object] = {"base_url": base_url, "project_keys": project_keys or ["PLAT"]}
    if extra_config:
        config_json.update(extra_config)
    return ConnectorRecord(
        id=uuid.uuid4() if connector_id is None else connector_id,
        connector_type="jira",
        name=name,
        status=status,
        config_json=config_json,
        credential_auth_kind=auth_kind,
        credential_secret_ref=secret_ref if credential_value is None else None,
        credential_value=credential_value,
    )


def build_google_drive_connector(
    *,
    name: str = "Shared Drive Docs",
    drive_id: str = "drive-001",
    folder_ids: list[str] | None = None,
    connector_id: uuid.UUID | None = None,
    status: str = "active",
    auth_kind: str = "oauth",
    secret_ref: str = "projects/test/secrets/google-drive-oauth",
    credential_value: str | None = None,
    extra_config: dict[str, object] | None = None,
) -> "ConnectorRecord":
    from app.repository import ConnectorRecord

    config_json: dict[str, object] = {"drive_id": drive_id}
    if folder_ids is not None:
        config_json["folder_ids"] = folder_ids
    if extra_config:
        config_json.update(extra_config)
    return ConnectorRecord(
        id=uuid.uuid4() if connector_id is None else connector_id,
        connector_type="google_drive",
        name=name,
        status=status,
        config_json=config_json,
        credential_auth_kind=auth_kind,
        credential_secret_ref=secret_ref if credential_value is None else None,
        credential_value=credential_value,
    )


def build_sync_job(
    *,
    connector_id: uuid.UUID,
    job_id: uuid.UUID | None = None,
    status: str = "queued",
    cursor_token: str | None = None,
    stats_json: dict[str, object] | None = None,
    triggered_by_user_id: uuid.UUID | None = None,
) -> "SyncJobRecord":
    from app.repository import SyncJobRecord

    return SyncJobRecord(
        id=uuid.uuid4() if job_id is None else job_id,
        connector_id=connector_id,
        status=status,
        cursor_token=cursor_token,
        stats_json={} if stats_json is None else stats_json,
        triggered_by_user_id=triggered_by_user_id,
    )


def build_in_memory_repository(
    *,
    connector: "ConnectorRecord | None" = None,
    connectors: dict[uuid.UUID, "ConnectorRecord"] | None = None,
    jobs: list["SyncJobRecord"] | None = None,
    source_documents: dict[tuple[uuid.UUID, str], "PersistedSourceDocument"] | None = None,
    document_chunks: dict[uuid.UUID, list["ChunkCandidate"]] | None = None,
) -> "InMemorySyncRepository":
    from tests.in_memory_repository import InMemorySyncRepository

    resolved_connectors = {} if connectors is None else dict(connectors)
    if connector is not None:
        resolved_connectors[connector.id] = connector
    return InMemorySyncRepository(
        connectors=resolved_connectors,
        jobs=[] if jobs is None else jobs,
        source_documents={} if source_documents is None else source_documents,
        document_chunks={} if document_chunks is None else document_chunks,
    )


def build_xlsx_export(sheets: dict[str, list[list[object]]]) -> bytes:
    shared_string_lookup: dict[str, int] = {}
    shared_strings: list[str] = []

    def to_shared_string_index(value: object) -> int:
        normalized = str(value)
        existing = shared_string_lookup.get(normalized)
        if existing is not None:
            return existing
        shared_string_lookup[normalized] = len(shared_strings)
        shared_strings.append(normalized)
        return len(shared_strings) - 1

    workbook_sheet_entries: list[str] = []
    workbook_relationship_entries: list[str] = []
    worksheet_payloads: dict[str, str] = {}

    for sheet_index, (title, rows) in enumerate(sheets.items(), start=1):
        relationship_id = f"rId{sheet_index}"
        sheet_path = f"worksheets/sheet{sheet_index}.xml"
        workbook_sheet_entries.append(
            f'<sheet name="{xml_escape(title)}" sheetId="{sheet_index}" r:id="{relationship_id}"/>'
        )
        workbook_relationship_entries.append(
            (
                '<Relationship Id="{relationship_id}" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                'Target="{sheet_path}"/>'
            ).format(relationship_id=relationship_id, sheet_path=sheet_path)
        )

        row_entries: list[str] = []
        for row_index, row in enumerate(rows, start=1):
            cell_entries: list[str] = []
            for column_index, value in enumerate(row, start=1):
                shared_string_index = to_shared_string_index(value)
                cell_ref = f"{column_name(column_index)}{row_index}"
                cell_entries.append(f'<c r="{cell_ref}" t="s"><v>{shared_string_index}</v></c>')
            row_entries.append(f'<row r="{row_index}">{"".join(cell_entries)}</row>')

        worksheet_payloads[f"xl/{sheet_path}"] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<sheetData>{"".join(row_entries)}</sheetData>'
            "</worksheet>"
        )

    shared_strings_payload = "".join(
        f"<si><t>{xml_escape(value)}</t></si>" for value in shared_strings
    )
    workbook_payload = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets>{"".join(workbook_sheet_entries)}</sheets>'
        "</workbook>"
    )
    workbook_relationships_payload = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'{"".join(workbook_relationship_entries)}'
        "</Relationships>"
    )
    content_types_payload = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/sharedStrings.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
        + "".join(
            (
                f'<Override PartName="/xl/worksheets/sheet{sheet_index}.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            )
            for sheet_index in range(1, len(sheets) + 1)
        )
        + "</Types>"
    )
    root_relationships_payload = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rIdWorkbook" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/>'
        "</Relationships>"
    )

    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", content_types_payload)
        archive.writestr("_rels/.rels", root_relationships_payload)
        archive.writestr("xl/workbook.xml", workbook_payload)
        archive.writestr("xl/_rels/workbook.xml.rels", workbook_relationships_payload)
        archive.writestr("xl/sharedStrings.xml", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            f'count="{len(shared_strings)}" uniqueCount="{len(shared_strings)}">'
            f"{shared_strings_payload}</sst>"
        ))
        for path, payload in worksheet_payloads.items():
            archive.writestr(path, payload)

    return buffer.getvalue()


def column_name(index: int) -> str:
    value = index
    result = ""
    while value > 0:
        value, remainder = divmod(value - 1, 26)
        result = chr(65 + remainder) + result
    return result
