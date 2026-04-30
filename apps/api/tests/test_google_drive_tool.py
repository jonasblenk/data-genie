from __future__ import annotations

import json
from io import BytesIO
from typing import cast
from unittest.mock import MagicMock
from unittest.mock import Mock
from unittest.mock import patch
from types import SimpleNamespace
from uuid import uuid4
from zipfile import ZipFile

from app.approvals.secrets import SecretResolver
from app.auth.service import CurrentActor
from data_genie_plugin_google_drive.api.tools.read import (
    AuthorizedGoogleDriveDocument,
    GoogleDriveDocumentTool,
    HttpResponse,
    PdfOcrTimeoutError,
    PdfOcrUnavailableError,
)


def make_actor(*, email: str = "alex@example.com", principal_ids: list[str] | None = None) -> CurrentActor:
    return CurrentActor(
        email=email,
        display_name="Alex Example",
        identity_provider="test",
        is_admin=False,
        is_auditor=False,
        principal_ids=principal_ids or [f"user:{email}"],
    )


class StaticSecretResolver(SecretResolver):
    def __init__(self, values: dict[str, str]) -> None:
        self.values = values

    def resolve(self, env_ref: str) -> str:
        return self.values[env_ref]


class RecordingTransport:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def request(
        self,
        *,
        method: str,
        url: str,
        headers: dict[str, str],
        query: dict[str, object] | None = None,
        body: bytes | None = None,
        timeout_seconds: float = 30.0,
    ) -> HttpResponse:
        self.calls.append(
            {
                "method": method,
                "url": url,
                "headers": headers,
                "query": query,
                "body": body,
                "timeout_seconds": timeout_seconds,
            }
        )
        if url.endswith("/values:batchGet"):
            return HttpResponse(
                status_code=200,
                body=json.dumps(
                    {
                        "valueRanges": [
                            {
                                "range": "Summary!A1:B2",
                                "values": [["Metric", "Value"], ["Revenue", "120000"]],
                            }
                        ]
                    }
                ).encode("utf-8"),
            )
        return HttpResponse(
            status_code=200,
            body=json.dumps(
                {"sheets": [{"properties": {"title": "Summary", "index": 0}}]}
            ).encode("utf-8"),
        )


def test_google_drive_document_tool_reads_spreadsheet_values_and_audits() -> None:
    session = Mock()
    transport = RecordingTransport()
    document_id = uuid4()

    class TestableGoogleDriveDocumentTool(GoogleDriveDocumentTool):
        def _load_authorized_document(self, **kwargs) -> AuthorizedGoogleDriveDocument:
            return AuthorizedGoogleDriveDocument(
                connector_id=uuid4(),
                document_id=document_id,
                external_id="sheet-123",
                title="JobelHome Report 2026",
                source_url="https://docs.google.com/spreadsheets/d/sheet-123/edit",
                mime_type="application/vnd.google-apps.spreadsheet",
                connector_config={},
                credential_auth_kind="oauth",
                credential_env_ref="env:DRIVE_TOKEN",
            )

    tool = TestableGoogleDriveDocumentTool(
        session=session,
        secret_resolver=StaticSecretResolver({"env:DRIVE_TOKEN": "drive-token"}),
        transport=transport,
    )
    actor = make_actor()

    result = tool.read_document(
        document_id=document_id,
        principal_ids=("group:finance",),
        actor=actor,
        request_id="req-drive-tool-1",
        citation_index=1,
        query="Summarize the report",
    )

    assert result.tool_name == "google_drive_read_document"
    assert "Structured Google Drive evidence:" in result.content
    assert "Title: JobelHome Report 2026" in result.content
    assert "Spreadsheet summary:" in result.content
    assert "Sheet excerpts:" in result.content
    assert "Revenue | 120000" in result.content
    assert len(transport.calls) == 2
    assert transport.calls[0]["url"] == "https://sheets.googleapis.com/v4/spreadsheets/sheet-123"
    assert transport.calls[1]["url"] == "https://sheets.googleapis.com/v4/spreadsheets/sheet-123/values:batchGet"
    audit_event = session.add.call_args.args[0]
    assert audit_event.event_name == "chat.tool_call.executed"
    metadata = cast(dict[str, object], audit_event.metadata_json)
    assert metadata["tool_name"] == "google_drive_read_document"


def test_google_drive_document_tool_execute_returns_tool_result() -> None:
    session = Mock()
    transport = RecordingTransport()
    document_id = uuid4()

    class TestableGoogleDriveDocumentTool(GoogleDriveDocumentTool):
        def _load_authorized_document(self, **kwargs) -> AuthorizedGoogleDriveDocument:
            return AuthorizedGoogleDriveDocument(
                connector_id=uuid4(),
                document_id=document_id,
                external_id="sheet-123",
                title="JobelHome Report 2026",
                source_url="https://docs.google.com/spreadsheets/d/sheet-123/edit",
                mime_type="application/vnd.google-apps.spreadsheet",
                connector_config={},
                credential_auth_kind="oauth",
                credential_env_ref="env:DRIVE_TOKEN",
            )

    tool = TestableGoogleDriveDocumentTool(
        session=session,
        secret_resolver=StaticSecretResolver({"env:DRIVE_TOKEN": "drive-token"}),
        transport=transport,
    )
    actor = make_actor(principal_ids=["group:finance"])

    result = tool.execute(
        actor=actor,
        request_id="req-drive-tool-execute-1",
        query="Summarize the report",
        arguments={"document_id": str(document_id), "citation_index": 2},
    )

    assert result.live_context is not None
    assert result.live_context.citation_indices == (2,)
    assert result.document_id == document_id
    assert result.title == "JobelHome Report 2026"
    assert result.source_url == "https://docs.google.com/spreadsheets/d/sheet-123/edit"
    assert result.result_summary == "Read live Google Drive content for JobelHome Report 2026."


def test_google_drive_document_tool_refreshes_oauth_refresh_token(monkeypatch) -> None:
    session = Mock()
    transport = RecordingTransport()

    class TestableGoogleDriveDocumentTool(GoogleDriveDocumentTool):
        def _load_authorized_document(self, **kwargs) -> AuthorizedGoogleDriveDocument:
            return AuthorizedGoogleDriveDocument(
                connector_id=uuid4(),
                document_id=uuid4(),
                external_id="sheet-123",
                title="JobelHome Report 2026",
                source_url="https://docs.google.com/spreadsheets/d/sheet-123/edit",
                mime_type="application/vnd.google-apps.spreadsheet",
                connector_config={},
                credential_auth_kind="oauth_refresh_token",
                credential_env_ref=None,
                credential_value="refresh-token-123",
            )

    monkeypatch.setattr(
        "data_genie_plugin_google_drive.api.tools.read.refresh_google_drive_access_token",
        lambda **_: SimpleNamespace(access_token="fresh-access-token"),
    )

    tool = TestableGoogleDriveDocumentTool(
        session=session,
        secret_resolver=StaticSecretResolver({}),
        transport=transport,
    )
    actor = make_actor()

    tool.read_document(
        document_id=uuid4(),
        principal_ids=("group:finance",),
        actor=actor,
        request_id="req-drive-tool-2",
        citation_index=1,
        query="Summarize the report",
    )

    headers = cast(dict[str, str], transport.calls[0]["headers"])
    assert headers["Authorization"] == "Bearer fresh-access-token"


def test_google_drive_document_tool_supports_stored_service_account_and_env_delegation(monkeypatch) -> None:
    monkeypatch.setenv("DATA_GENIE_TEST_DELEGATED_EMAIL", "reader@example.com")

    transport = Mock()
    transport.request.return_value = HttpResponse(
        status_code=200,
        body=json.dumps({"access_token": "service-account-token"}).encode("utf-8"),
    )
    tool = GoogleDriveDocumentTool(
        session=Mock(),
        secret_resolver=StaticSecretResolver({}),
        transport=transport,
    )

    credential_json = json.dumps(
        {
            "client_email": "service-account@example.com",
            "private_key": "-----BEGIN PRIVATE KEY-----\\nkey\\n-----END PRIVATE KEY-----\\n",
            "token_uri": "https://oauth2.googleapis.com/token",
        }
    )

    with patch("data_genie_plugin_google_drive.api.tools.read.jwt.encode", return_value="signed-assertion"):
        access_token = tool._resolve_access_token(
            document=AuthorizedGoogleDriveDocument(
                connector_id=uuid4(),
                document_id=uuid4(),
                external_id="doc-123",
                title="Drive doc",
                source_url=None,
                mime_type="application/pdf",
                connector_config={"delegated_user_email": "env:DATA_GENIE_TEST_DELEGATED_EMAIL"},
                credential_auth_kind="service_account",
                credential_env_ref=None,
                credential_value=credential_json,
            )
        )

    assert access_token == "service-account-token"
    request_call = transport.request.call_args.kwargs
    assert request_call["url"] == "https://oauth2.googleapis.com/token"
    assert b"signed-assertion" in request_call["body"]


def test_google_drive_document_tool_reads_pdf_text_and_audits() -> None:
    session = Mock()
    transport = Mock()
    transport.request.return_value = HttpResponse(status_code=200, body=b"%PDF-test")
    document_id = uuid4()

    class TestableGoogleDriveDocumentTool(GoogleDriveDocumentTool):
        def _load_authorized_document(self, **kwargs) -> AuthorizedGoogleDriveDocument:
            return AuthorizedGoogleDriveDocument(
                connector_id=uuid4(),
                document_id=document_id,
                external_id="pdf-123",
                title="JobelHome Platform Pitch",
                source_url="https://drive.google.com/file/d/pdf-123/view",
                mime_type="application/pdf",
                connector_config={},
                credential_auth_kind="oauth",
                credential_env_ref="env:DRIVE_TOKEN",
            )

    tool = TestableGoogleDriveDocumentTool(
        session=session,
        secret_resolver=StaticSecretResolver({"env:DRIVE_TOKEN": "drive-token"}),
        transport=transport,
    )
    actor = make_actor()

    fake_page = MagicMock()
    fake_page.extract_text.return_value = "Slide 1\nJobelHome Platform"
    fake_reader = MagicMock()
    fake_reader.pages = [fake_page]

    with patch("data_genie_plugin_google_drive.api.tools.read.PdfReader", return_value=fake_reader) as reader_class:
        result = tool.read_document(
            document_id=document_id,
            principal_ids=("group:finance",),
            actor=actor,
            request_id="req-drive-tool-2",
            citation_index=2,
            query="Pitch JobelHome Platform",
    )

    assert "Structured Google Drive evidence:" in result.content
    assert "Evidence excerpt:" in result.content
    assert "JobelHome Platform" in result.content
    reader_class.assert_called_once()
    transport.request.assert_called_once_with(
        method="GET",
        url="https://www.googleapis.com/drive/v3/files/pdf-123",
        headers={"Authorization": "Bearer drive-token"},
        query={"alt": "media"},
        timeout_seconds=30.0,
    )
    audit_event = session.add.call_args.args[0]
    assert audit_event.event_name == "chat.tool_call.executed"
    metadata = cast(dict[str, object], audit_event.metadata_json)
    assert metadata["mime_type"] == "application/pdf"
    live_read = cast(dict[str, object], metadata["live_read"])
    assert live_read["pdf_text_source"] == "embedded_pdf_text"
    assert live_read["pdf_ocr_status"] == "not_needed"


def test_google_drive_document_tool_uses_pdf_ocr_fallback_when_text_layer_is_empty() -> None:
    session = Mock()
    transport = Mock()
    transport.request.return_value = HttpResponse(status_code=200, body=b"%PDF-test")
    document_id = uuid4()

    class TestableGoogleDriveDocumentTool(GoogleDriveDocumentTool):
        def _load_authorized_document(self, **kwargs) -> AuthorizedGoogleDriveDocument:
            return AuthorizedGoogleDriveDocument(
                connector_id=uuid4(),
                document_id=document_id,
                external_id="pdf-ocr-123",
                title="Scanned JobelHome Platform Pitch",
                source_url="https://drive.google.com/file/d/pdf-ocr-123/view",
                mime_type="application/pdf",
                connector_config={},
                credential_auth_kind="oauth",
                credential_env_ref="env:DRIVE_TOKEN",
            )

    tool = TestableGoogleDriveDocumentTool(
        session=session,
        secret_resolver=StaticSecretResolver({"env:DRIVE_TOKEN": "drive-token"}),
        transport=transport,
    )
    actor = make_actor()

    initial_page = MagicMock()
    initial_page.extract_text.return_value = ""
    ocr_page = MagicMock()
    ocr_page.extract_text.return_value = "Scanned platform overview"
    initial_reader = MagicMock()
    initial_reader.pages = [initial_page]
    ocr_reader = MagicMock()
    ocr_reader.pages = [ocr_page]

    with (
        patch(
            "data_genie_plugin_google_drive.api.tools.read.PdfReader",
            side_effect=[initial_reader, ocr_reader],
        ),
        patch(
            "data_genie_plugin_google_drive.api.tools.read._run_pdf_ocr_fallback",
            return_value=b"%PDF-ocr-output",
        ) as ocr_runner,
    ):
        result = tool.read_document(
            document_id=document_id,
            principal_ids=("group:finance",),
            actor=actor,
            request_id="req-drive-tool-pdf-ocr",
            citation_index=2,
            query="Pitch JobelHome Platform",
        )

    assert "Text source: OCR fallback (OCRmyPDF)" in result.content
    assert "Scanned platform overview" in result.content
    ocr_runner.assert_called_once()
    metadata = cast(dict[str, object], session.add.call_args.args[0].metadata_json)
    live_read = cast(dict[str, object], metadata["live_read"])
    assert live_read["pdf_text_source"] == "ocr_fallback"
    assert live_read["pdf_ocr_attempted"] is True
    assert live_read["pdf_ocr_status"] == "succeeded"


def test_google_drive_document_tool_handles_missing_pdf_ocr_dependency_gracefully() -> None:
    session = Mock()
    transport = Mock()
    transport.request.return_value = HttpResponse(status_code=200, body=b"%PDF-test")
    document_id = uuid4()

    class TestableGoogleDriveDocumentTool(GoogleDriveDocumentTool):
        def _load_authorized_document(self, **kwargs) -> AuthorizedGoogleDriveDocument:
            return AuthorizedGoogleDriveDocument(
                connector_id=uuid4(),
                document_id=document_id,
                external_id="pdf-missing-ocr-123",
                title="Scanned Contract",
                source_url="https://drive.google.com/file/d/pdf-missing-ocr-123/view",
                mime_type="application/pdf",
                connector_config={},
                credential_auth_kind="oauth",
                credential_env_ref="env:DRIVE_TOKEN",
            )

    tool = TestableGoogleDriveDocumentTool(
        session=session,
        secret_resolver=StaticSecretResolver({"env:DRIVE_TOKEN": "drive-token"}),
        transport=transport,
    )
    actor = make_actor()

    empty_page = MagicMock()
    empty_page.extract_text.return_value = ""
    empty_reader = MagicMock()
    empty_reader.pages = [empty_page]

    with (
        patch("data_genie_plugin_google_drive.api.tools.read.PdfReader", return_value=empty_reader),
        patch(
            "data_genie_plugin_google_drive.api.tools.read._run_pdf_ocr_fallback",
            side_effect=PdfOcrUnavailableError("Local OCR dependencies are unavailable."),
        ),
    ):
        result = tool.read_document(
            document_id=document_id,
            principal_ids=("group:finance",),
            actor=actor,
            request_id="req-drive-tool-pdf-ocr-missing",
            citation_index=2,
            query="Read scanned contract",
        )

    assert "Text source: No extractable text" in result.content
    assert "local OCR dependencies are unavailable" in result.content
    assert "No live content was returned." not in result.content
    metadata = cast(dict[str, object], session.add.call_args.args[0].metadata_json)
    live_read = cast(dict[str, object], metadata["live_read"])
    assert live_read["pdf_text_source"] == "no_extractable_text"
    assert live_read["pdf_ocr_status"] == "dependency_unavailable"


def test_google_drive_document_tool_handles_pdf_ocr_timeout_gracefully() -> None:
    session = Mock()
    transport = Mock()
    transport.request.return_value = HttpResponse(status_code=200, body=b"%PDF-test")
    document_id = uuid4()

    class TestableGoogleDriveDocumentTool(GoogleDriveDocumentTool):
        def _load_authorized_document(self, **kwargs) -> AuthorizedGoogleDriveDocument:
            return AuthorizedGoogleDriveDocument(
                connector_id=uuid4(),
                document_id=document_id,
                external_id="pdf-timeout-123",
                title="Scanned Timeout File",
                source_url="https://drive.google.com/file/d/pdf-timeout-123/view",
                mime_type="application/pdf",
                connector_config={},
                credential_auth_kind="oauth",
                credential_env_ref="env:DRIVE_TOKEN",
            )

    tool = TestableGoogleDriveDocumentTool(
        session=session,
        secret_resolver=StaticSecretResolver({"env:DRIVE_TOKEN": "drive-token"}),
        transport=transport,
    )
    actor = make_actor()

    empty_page = MagicMock()
    empty_page.extract_text.return_value = ""
    empty_reader = MagicMock()
    empty_reader.pages = [empty_page]

    with (
        patch("data_genie_plugin_google_drive.api.tools.read.PdfReader", return_value=empty_reader),
        patch(
            "data_genie_plugin_google_drive.api.tools.read._run_pdf_ocr_fallback",
            side_effect=PdfOcrTimeoutError("Local OCR fallback timed out after 20 seconds."),
        ),
    ):
        result = tool.read_document(
            document_id=document_id,
            principal_ids=("group:finance",),
            actor=actor,
            request_id="req-drive-tool-pdf-ocr-timeout",
            citation_index=2,
            query="Read scanned timeout file",
        )

    assert "Text source: No extractable text" in result.content
    assert "OCR fallback timed out" in result.content
    metadata = cast(dict[str, object], session.add.call_args.args[0].metadata_json)
    live_read = cast(dict[str, object], metadata["live_read"])
    assert live_read["pdf_ocr_attempted"] is True
    assert live_read["pdf_ocr_status"] == "timed_out"


def test_google_drive_document_tool_reads_docx_text_and_audits() -> None:
    session = Mock()
    transport = Mock()
    document_id = uuid4()

    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr(
            "word/document.xml",
            (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                "<w:body>"
                "<w:p><w:r><w:t>Quarterly summary</w:t></w:r></w:p>"
                "<w:p><w:r><w:t>Revenue increased 18%</w:t></w:r></w:p>"
                "</w:body>"
                "</w:document>"
            ).encode("utf-8"),
        )
    transport.request.return_value = HttpResponse(status_code=200, body=buffer.getvalue())

    class TestableGoogleDriveDocumentTool(GoogleDriveDocumentTool):
        def _load_authorized_document(self, **kwargs) -> AuthorizedGoogleDriveDocument:
            return AuthorizedGoogleDriveDocument(
                connector_id=uuid4(),
                document_id=document_id,
                external_id="docx-123",
                title="Quarterly Summary",
                source_url="https://drive.google.com/file/d/docx-123/view",
                mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                connector_config={},
                credential_auth_kind="oauth",
                credential_env_ref="env:DRIVE_TOKEN",
            )

    tool = TestableGoogleDriveDocumentTool(
        session=session,
        secret_resolver=StaticSecretResolver({"env:DRIVE_TOKEN": "drive-token"}),
        transport=transport,
    )
    actor = make_actor()

    result = tool.read_document(
        document_id=document_id,
        principal_ids=("group:finance",),
        actor=actor,
        request_id="req-drive-tool-3",
        citation_index=3,
        query="Summarize the quarterly summary",
    )

    assert "Structured Google Drive evidence:" in result.content
    assert "Evidence excerpt:" in result.content
    assert "Quarterly summary" in result.content
    assert "Revenue increased 18%" in result.content
    transport.request.assert_called_once_with(
        method="GET",
        url="https://www.googleapis.com/drive/v3/files/docx-123",
        headers={"Authorization": "Bearer drive-token"},
        query={"alt": "media"},
        timeout_seconds=30.0,
    )
    audit_event = session.add.call_args.args[0]
    assert audit_event.event_name == "chat.tool_call.executed"
    assert (
        cast(dict[str, object], audit_event.metadata_json)["mime_type"]
        == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )


def test_google_drive_document_tool_reads_folder_metadata_instead_of_failing() -> None:
    session = Mock()
    transport = Mock()
    document_id = uuid4()
    transport.request.return_value = HttpResponse(
        status_code=200,
        body=json.dumps(
            {
                "id": "folder-123",
                "name": "JobelHome Platform",
                "mimeType": "application/vnd.google-apps.folder",
                "webViewLink": "https://drive.google.com/drive/folders/folder-123",
                "parents": ["parent-1", "parent-2"],
            }
        ).encode("utf-8"),
    )

    class TestableGoogleDriveDocumentTool(GoogleDriveDocumentTool):
        def _load_authorized_document(self, **kwargs) -> AuthorizedGoogleDriveDocument:
            return AuthorizedGoogleDriveDocument(
                connector_id=uuid4(),
                document_id=document_id,
                external_id="folder-123",
                title="JobelHome Platform",
                source_url="https://drive.google.com/drive/folders/folder-123",
                mime_type="application/vnd.google-apps.folder",
                connector_config={},
                credential_auth_kind="oauth",
                credential_env_ref="env:DRIVE_TOKEN",
            )

    tool = TestableGoogleDriveDocumentTool(
        session=session,
        secret_resolver=StaticSecretResolver({"env:DRIVE_TOKEN": "drive-token"}),
        transport=transport,
    )
    actor = make_actor()

    result = tool.read_document(
        document_id=document_id,
        principal_ids=("group:finance",),
        actor=actor,
        request_id="req-drive-tool-folder",
        citation_index=4,
        query="What is inside JobelHome Platform?",
    )

    assert "Structured Google Drive evidence:" in result.content
    assert "Folder metadata:" in result.content
    assert "Folder: JobelHome Platform" in result.content
    assert "Type: Google Drive folder" in result.content
    assert "Parent IDs: parent-1, parent-2" in result.content
    assert "Source URL: https://drive.google.com/drive/folders/folder-123" in result.content
    transport.request.assert_called_once_with(
        method="GET",
        url="https://www.googleapis.com/drive/v3/files/folder-123",
        headers={
            "Authorization": "Bearer drive-token",
            "Accept": "application/json",
        },
        query={"fields": "id,name,mimeType,webViewLink,parents"},
        timeout_seconds=30.0,
    )
    audit_event = session.add.call_args.args[0]
    assert audit_event.event_name == "chat.tool_call.executed"
    metadata = cast(dict[str, object], audit_event.metadata_json)
    assert metadata["mime_type"] == "application/vnd.google-apps.folder"
