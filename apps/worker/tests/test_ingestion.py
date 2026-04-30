from data_genie_plugin_base import ConnectorType
from app.ingestion import build_documents, generate_chunk_candidates
from app.normalizers import NormalizedSourceDocument
from app.sync import execute_connector_sync
from data_genie_plugin_google_drive.worker.normalize import normalize_google_drive_file
from data_genie_plugin_jira.worker.normalize import normalize_jira_issue


def test_normalize_jira_issue_includes_comments_and_acl_metadata() -> None:
    document = normalize_jira_issue(
        {
            "key": "PLAT-42",
            "summary": "Fix connector retry logic",
            "description": "Retries should be idempotent.",
            "project_key": "PLAT",
            "issue_type": "Task",
            "status": "In Progress",
            "labels": ["backend", "sync"],
            "source_url": "https://jira.example.com/browse/PLAT-42",
            "updated_at": "2026-03-19T15:00:00Z",
            "allowed_principal_ids": ["group:platform", "alex@example.com", "user:alex@example.com"],
            "jira_acl": {
                "version": 1,
                "project_key": "PLAT",
                "browse_holders": [{"type": "group", "value": "group-123"}],
                "issue_security_level_id": None,
                "issue_security_holders": [],
                "reporter_account_id": "acct-1",
                "assignee_account_id": None,
                "unresolved_holder_types": [],
                "is_complete": True,
                "mode": "full",
                "resolution_warnings": [],
            },
            "comments": [
                {"author": "Alex", "body": "Need to preserve cursor tokens."},
                {"author": "Sam", "body": "Also add audit coverage."},
            ],
        }
    )

    assert document.source_document_id == "jira:PLAT-42"
    assert "Comments:" in document.text
    assert "Alex: Need to preserve cursor tokens." in document.text
    assert document.allowed_principal_ids == ("group:platform", "user:alex@example.com")
    assert document.metadata["comment_count"] == 2
    assert document.metadata["jira_acl"]["reporter_account_id"] == "acct-1"


def test_normalize_google_drive_file_preserves_path_and_owners() -> None:
    document = normalize_google_drive_file(
        {
            "id": "file-123",
            "name": "Connector rollout plan",
            "drive_id": "drive-001",
            "path": ["Shared Drives", "Platform", "Roadmaps"],
            "parent_ids": ["folder-123"],
            "owners": ["Alex Example", "Sam Example"],
            "mime_type": "application/vnd.google-apps.document",
            "web_view_link": "https://drive.google.com/file-123",
            "text_content": "Ship the ingestion and retrieval milestones.",
            "allowed_principal_ids": ["group:platform"],
        }
    )

    assert document.source_document_id == "google_drive:file-123"
    assert "Path: Shared Drives / Platform / Roadmaps" in document.text
    assert document.metadata["path_text"] == "Shared Drives / Platform / Roadmaps"
    assert document.metadata["owners"] == ["Alex Example", "Sam Example"]
    assert document.metadata["parent_ids"] == ["folder-123"]
    assert document.source_url == "https://drive.google.com/file-123"


def test_normalize_google_drive_file_strips_nul_bytes_from_text_fields() -> None:
    document = normalize_google_drive_file(
        {
            "id": "file-\x00123",
            "name": "Con\x00nector rollout",
            "drive_id": "drive-\x00001",
            "path": ["Shared\x00 Drives", "Plat\x00form"],
            "parent_ids": ["folder-\x00123"],
            "owners": ["Alex\x00 Example"],
            "mime_type": "text/plain",
            "web_view_link": "https://drive.google.com/file-\x00123",
            "text_content": "Ship\x00 the ingestion plan.",
            "updated_at": "2026-03-23T10:00:00\x00Z",
            "allowed_principal_ids": ["group:plat\x00form"],
        }
    )

    assert "\x00" not in document.external_id
    assert "\x00" not in document.title
    assert "\x00" not in document.text
    assert document.source_url is not None and "\x00" not in document.source_url
    assert document.updated_at is not None and "\x00" not in document.updated_at
    assert "\x00" not in document.allowed_principal_ids[0]
    assert all("\x00" not in owner for owner in document.metadata["owners"])
    assert all("\x00" not in path_part for path_part in document.metadata["path"])
    assert all("\x00" not in parent_id for parent_id in document.metadata["parent_ids"])


def test_generate_chunk_candidates_propagates_acl_metadata() -> None:
    normalized_document = normalize_jira_issue(
        {
            "key": "PLAT-7",
            "summary": "Large issue",
            "description": "Paragraph " * 250,
            "allowed_principal_ids": ["group:platform"],
            "jira_acl": {
                "version": 1,
                "project_key": "PLAT",
                "browse_holders": [{"type": "group", "value": "group-123"}],
                "issue_security_level_id": None,
                "issue_security_holders": [],
                "reporter_account_id": None,
                "assignee_account_id": None,
                "unresolved_holder_types": [],
                "is_complete": True,
                "mode": "full",
                "resolution_warnings": [],
            },
            "comments": [],
        }
    )

    chunks = generate_chunk_candidates([normalized_document], chunk_size=120, chunk_overlap=20)

    assert len(chunks) > 1
    assert all(chunk.allowed_principal_ids == ("group:platform",) for chunk in chunks)
    assert all(chunk.metadata["source_document_id"] == "jira:PLAT-7" for chunk in chunks)
    assert all(chunk.metadata["jira_acl"]["mode"] == "full" for chunk in chunks)
    assert chunks[0].citation_text.startswith("Large issue")
    assert all(not chunk.content.startswith("Document: Large issue") for chunk in chunks)


def test_generate_chunk_candidates_prefixes_google_drive_path_context_on_every_chunk() -> None:
    document = normalize_google_drive_file(
        {
            "id": "file-123",
            "name": "202501",
            "path": ["shared", "jonas_blenk", "salary_slips"],
            "text_content": "Salary slip details. " * 80,
            "allowed_principal_ids": ["group:platform"],
        }
    )

    chunks = generate_chunk_candidates([document], chunk_size=120, chunk_overlap=20)

    assert len(chunks) > 1
    assert all(chunk.content.startswith("Document: 202501") for chunk in chunks)
    assert all("Path: shared / jonas_blenk / salary_slips" in chunk.content for chunk in chunks)
    assert chunks[0].content.count("Document: 202501") == 1
    assert chunks[0].content.count("Path: shared / jonas_blenk / salary_slips") == 1


def test_generate_chunk_candidates_uses_row_windows_for_csv_content() -> None:
    rows = ["timestamp,value,status"]
    rows.extend(f"2026-03-23T10:{index:02d}:00Z,{index},ok" for index in range(120))
    document = normalize_google_drive_file(
        {
            "id": "file-csv-123",
            "name": "telemetry.csv",
            "path": ["shared", "metrics"],
            "text_content": "\n".join(rows),
            "mime_type": "text/csv",
            "allowed_principal_ids": ["group:platform"],
        }
    )

    chunks = generate_chunk_candidates([document], chunk_size=120, chunk_overlap=20)

    assert 2 <= len(chunks) < 20
    assert all(chunk.content.startswith("Document: telemetry.csv") for chunk in chunks)
    assert all("timestamp,value,status" in chunk.content for chunk in chunks)
    assert chunks[0].content.count("timestamp,value,status") == 1


def test_generate_chunk_candidates_preserves_sheet_headers_for_spreadsheets() -> None:
    document = normalize_google_drive_file(
        {
            "id": "sheet-123",
            "name": "energy-monitor",
            "path": ["shared", "reports"],
            "mime_type": "application/vnd.google-apps.spreadsheet",
            "text_content": "\n".join(
                [
                    "Sheet: Summary",
                    "month | usage | cost",
                    "January | 120 | 20",
                    "February | 140 | 24",
                    "March | 110 | 18",
                    "",
                    "Sheet: Details",
                    "timestamp | usage",
                ]
                + [f"2026-03-23T10:{index:02d}:00Z | {index}" for index in range(40)]
            ),
            "allowed_principal_ids": ["group:platform"],
        }
    )

    chunks = generate_chunk_candidates([document], chunk_size=120, chunk_overlap=20)

    assert len(chunks) >= 2
    assert any("Sheet: Summary" in chunk.content for chunk in chunks)
    assert any("Sheet: Details" in chunk.content for chunk in chunks)
    detail_chunks = [chunk for chunk in chunks if "Sheet: Details" in chunk.content]
    assert detail_chunks
    assert all("timestamp | usage" in chunk.content for chunk in detail_chunks)


def test_generate_chunk_candidates_supports_mime_type_chunking_overrides() -> None:
    rows = ["timestamp,value,status"]
    rows.extend(f"2026-03-23T10:{index:02d}:00Z,{index},ok" for index in range(60))
    document = normalize_google_drive_file(
        {
            "id": "file-csv-override",
            "name": "override.csv",
            "path": ["shared", "metrics"],
            "text_content": "\n".join(rows),
            "mime_type": "text/csv",
            "allowed_principal_ids": ["group:platform"],
        }
    )

    default_chunks = generate_chunk_candidates([document], chunk_size=120, chunk_overlap=20)
    overridden_chunks = generate_chunk_candidates(
        [document],
        chunk_size=120,
        chunk_overlap=20,
        chunking_config={
            "mime_type_overrides": {
                "text/csv": {
                    "chunk_size": 40,
                    "chunk_overlap": 0,
                }
            }
        },
    )

    assert len(overridden_chunks) > len(default_chunks)
    assert all("timestamp,value,status" in chunk.content for chunk in overridden_chunks)


def test_generate_chunk_candidates_uses_google_drive_tabular_defaults() -> None:
    rows = ["timestamp,value,status"]
    rows.extend(f"2026-03-23T10:{index:02d}:00Z,{index},ok" for index in range(60))
    document = normalize_google_drive_file(
        {
            "id": "file-csv-default",
            "name": "default.csv",
            "path": ["shared", "metrics"],
            "text_content": "\n".join(rows),
            "mime_type": "text/csv",
            "allowed_principal_ids": ["group:platform"],
        }
    )

    default_chunks = generate_chunk_candidates([document], chunk_size=120, chunk_overlap=20)
    explicit_chunks = generate_chunk_candidates(
        [document],
        chunk_size=120,
        chunk_overlap=20,
        chunking_config={
            "mime_type_overrides": {
                "text/csv": {
                    "chunk_size": 80,
                    "chunk_overlap": 0,
                }
            }
        },
    )

    assert len(default_chunks) == len(explicit_chunks)
    assert [chunk.content for chunk in default_chunks] == [chunk.content for chunk in explicit_chunks]


def test_build_documents_keeps_chunking_metadata_minimal() -> None:
    document = NormalizedSourceDocument(
        connector_type="google_drive",
        external_id="file-giant-meta",
        title="Large metadata file",
        text="content",
        source_url="https://drive.google.com/file-giant-meta",
        mime_type="text/plain",
        updated_at="2026-03-23T10:00:00Z",
        allowed_principal_ids=tuple(f"group:team-{index}" for index in range(40)),
        metadata={
            "path": [f"segment-{index}" for index in range(40)],
            "owners": [f"Owner {index}" for index in range(20)],
            "parent_ids": [f"folder-{index}" for index in range(20)],
            "web_view_link": "https://drive.google.com/file-giant-meta",
        },
    )

    built_documents = build_documents([document])

    assert len(built_documents) == 1
    assert built_documents[0].metadata == {"source_document_id": "google_drive:file-giant-meta"}


def test_generate_chunk_candidates_handles_large_source_metadata() -> None:
    document = NormalizedSourceDocument(
        connector_type="google_drive",
        external_id="file-giant-meta",
        title="Large metadata file",
        text="Paragraph " * 200,
        source_url="https://drive.google.com/file-giant-meta",
        mime_type="text/plain",
        updated_at="2026-03-23T10:00:00Z",
        allowed_principal_ids=tuple(f"group:team-{index}" for index in range(40)),
        metadata={
            "path": [f"segment-{index}" for index in range(40)],
            "owners": [f"Owner {index}" for index in range(20)],
            "parent_ids": [f"folder-{index}" for index in range(20)],
            "web_view_link": "https://drive.google.com/file-giant-meta",
        },
    )

    chunks = generate_chunk_candidates([document], chunk_size=120, chunk_overlap=20)

    assert len(chunks) > 1
    assert chunks[0].metadata["source_document_id"] == "google_drive:file-giant-meta"
    assert len(chunks[0].allowed_principal_ids) == 40


def test_execute_connector_sync_returns_documents_and_chunks() -> None:
    result = execute_connector_sync(
        "google_drive",
        [
            {
                "id": "file-001",
                "name": "Platform handbook",
                "text_content": "Authentication checks. " * 80,
                "allowed_principal_ids": ["group:platform", "group:engineering"],
                "owners": ["Alex Example"],
                "path": ["Shared Drives", "Platform"],
                "mime_type": "application/pdf",
                "web_view_link": "https://drive.google.com/file-001",
            }
        ],
        chunk_size=140,
        chunk_overlap=20,
    )

    assert result.connector_type == "google_drive"
    assert result.document_count == 1
    assert result.chunk_count >= 1
    assert result.normalized_documents[0].source_document_id == "google_drive:file-001"
    assert result.chunks[0].allowed_principal_ids == ("group:platform", "group:engineering")


def test_execute_connector_sync_skips_google_drive_folders() -> None:
    result = execute_connector_sync(
        "google_drive",
        [
            {
                "id": "folder-001",
                "name": "Roadmaps",
                "allowed_principal_ids": ["group:platform"],
                "owners": ["Alex Example"],
                "path": ["Shared Drives", "Platform"],
                "mime_type": "application/vnd.google-apps.folder",
                "web_view_link": "https://drive.google.com/drive/folders/folder-001",
            },
            {
                "id": "file-001",
                "name": "Platform handbook",
                "text_content": "Authentication checks. " * 20,
                "allowed_principal_ids": ["group:platform"],
                "owners": ["Alex Example"],
                "path": ["Shared Drives", "Platform", "Roadmaps"],
                "mime_type": "application/pdf",
                "web_view_link": "https://drive.google.com/file-001",
            },
        ],
        chunk_size=140,
        chunk_overlap=20,
    )

    assert result.document_count == 1
    assert result.normalized_documents[0].external_id == "file-001"
    assert all(document.mime_type != "application/vnd.google-apps.folder" for document in result.normalized_documents)
    assert all(chunk.mime_type != "application/vnd.google-apps.folder" for chunk in result.chunks)


def test_execute_connector_sync_applies_chunking_config_overrides() -> None:
    payload = {
        "id": "file-001",
        "name": "override.csv",
        "text_content": "\n".join(
            ["timestamp,value,status"]
            + [f"2026-03-23T10:{index:02d}:00Z,{index},ok" for index in range(60)]
        ),
        "allowed_principal_ids": ["group:platform"],
        "owners": ["Alex Example"],
        "path": ["Shared Drives", "Platform"],
        "mime_type": "text/csv",
        "web_view_link": "https://drive.google.com/file-001",
    }

    default_result = execute_connector_sync(
        "google_drive",
        [payload],
        chunk_size=140,
        chunk_overlap=20,
    )
    overridden_result = execute_connector_sync(
        "google_drive",
        [payload],
        chunk_size=140,
        chunk_overlap=20,
        chunking_config={
            "mime_type_overrides": {
                "text/csv": {
                    "chunk_size": 40,
                    "chunk_overlap": 0,
                }
            }
        },
    )

    assert overridden_result.chunk_count > default_result.chunk_count
