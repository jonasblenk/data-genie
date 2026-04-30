from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO
import json
import shutil
import subprocess
from tempfile import TemporaryDirectory
from typing import Any, Protocol
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import UUID
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from data_genie_shared.config_refs import ConfigReferenceError, resolve_string_value
import jwt
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.approvals.secrets import SecretResolver
from data_genie_plugin_base import CurrentActor
from app.config import get_settings
from app.chat.providers import LiveDocumentContext
from app.chat.tool_schemas import ToolExecutionResult
from data_genie_shared.parsing import read_string_list as _read_string_list
from data_genie_plugin_google_drive.api.oauth import refresh_google_drive_access_token
from data_genie_plugin_google_drive.shared.credentials import (
    decode_service_account_secret,
    require_service_account_field,
)
from data_genie_plugin_base import ConnectorType
from app.db.models import (
    AuditActorType,
    AuditEvent,
    AuditSeverity,
    Connector,
    ConnectorCredential,
    DocumentChunk,
    DocumentStatus,
    SourceDocument,
)


@dataclass(frozen=True, slots=True)
class HttpResponse:
    status_code: int
    body: bytes


class HttpTransport(Protocol):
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
        ...


class UrlLibHttpTransport:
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
        resolved_url = url
        if query:
            encoded_query = urlencode(query, doseq=True)
            if encoded_query:
                separator = "&" if "?" in resolved_url else "?"
                resolved_url = f"{resolved_url}{separator}{encoded_query}"
        request = Request(url=resolved_url, method=method, headers=headers, data=body)
        try:
            with urlopen(request, timeout=timeout_seconds) as response:
                return HttpResponse(status_code=response.status, body=response.read())
        except HTTPError as exc:
            return HttpResponse(status_code=exc.code, body=exc.read())


@dataclass(frozen=True, slots=True)
class AuthorizedGoogleDriveDocument:
    connector_id: UUID
    document_id: UUID
    external_id: str
    title: str
    source_url: str | None
    mime_type: str | None
    connector_config: dict[str, Any]
    credential_auth_kind: str
    credential_env_ref: str | None
    credential_value: str | None = None


@dataclass(frozen=True, slots=True)
class GoogleDriveLiveReadContent:
    raw_content: str
    evidence_metadata: dict[str, Any]


@dataclass(frozen=True, slots=True)
class PdfTextExtractionResult:
    text: str
    text_source: str
    page_count: int
    file_size_bytes: int
    ocr_attempted: bool
    ocr_status: str
    empty_reason: str | None = None
    ocr_error: str | None = None


class PdfOcrUnavailableError(RuntimeError):
    """Raised when the local OCR toolchain cannot be used."""


class PdfOcrTimeoutError(RuntimeError):
    """Raised when the local OCR fallback exceeds its runtime budget."""


class PdfOcrFailedError(RuntimeError):
    """Raised when the local OCR fallback fails."""


@dataclass(slots=True)
class GoogleDriveDocumentTool:
    session: Session
    secret_resolver: SecretResolver
    transport: HttpTransport
    session_factory: Callable[[], Session] | None = None
    request_timeout_seconds: float = 30.0
    max_content_characters: int = 24000
    max_sheet_count: int = 6
    max_rows_per_sheet: int = 250
    max_cells_per_row: int = 32
    max_parallel_workers: int = 4
    max_pdf_ocr_file_size_bytes: int = 10_000_000
    max_pdf_ocr_pages: int = 20
    pdf_ocr_timeout_seconds: float = 20.0
    name: str = "google_drive_read_document"
    connector_type: ConnectorType = "google_drive"

    def read_document(
        self,
        *,
        document_id: UUID,
        principal_ids: list[str] | tuple[str, ...],
        actor: CurrentActor,
        request_id: str,
        citation_index: int,
        query: str,
    ) -> LiveDocumentContext:
        document: AuthorizedGoogleDriveDocument | None = None
        try:
            document = self._load_authorized_document(document_id=document_id, principal_ids=principal_ids)
            access_token = self._resolve_access_token(document=document)
            content = self._fetch_document_content(document=document, access_token=access_token)
            structured_content = _format_google_drive_live_evidence(
                title=document.title,
                source_url=document.source_url,
                mime_type=document.mime_type,
                raw_content=content.raw_content,
                evidence_metadata=content.evidence_metadata,
            )
            truncated_content = _truncate_content(structured_content, max_characters=self.max_content_characters)
            live_context = LiveDocumentContext(
                tool_name=self.name,
                connector_type=self.connector_type,
                title=document.title,
                source_url=document.source_url,
                content=truncated_content,
                citation_indices=(citation_index,),
            )
            self.session.add(
                AuditEvent(
                    event_name="chat.tool_call.executed",
                    actor_type=AuditActorType.USER,
                    actor_id=actor.email,
                    severity=AuditSeverity.INFO,
                    request_id=request_id,
                    target_type="source_document",
                    target_id=str(document.document_id),
                    metadata_json={
                        "tool_name": live_context.tool_name,
                        "connector_id": str(document.connector_id),
                        "connector_type": self.connector_type,
                        "document_id": str(document.document_id),
                        "external_id": document.external_id,
                        "mime_type": document.mime_type,
                        "citation_index": citation_index,
                        "query": query,
                        "content_length": len(truncated_content),
                        "live_read": content.evidence_metadata,
                    },
                )
            )
            return live_context
        except Exception as exc:
            self.session.add(
                AuditEvent(
                    event_name="chat.tool_call.failed",
                    actor_type=AuditActorType.USER,
                    actor_id=actor.email,
                    severity=AuditSeverity.WARNING,
                    request_id=request_id,
                    target_type="source_document",
                    target_id=None if document is None else str(document.document_id),
                    metadata_json={
                        "tool_name": "google_drive_read_document",
                        "connector_type": self.connector_type,
                        "document_id": None if document is None else str(document.document_id),
                        "citation_index": citation_index,
                        "query": query,
                        "error": str(exc),
                    },
                )
            )
            raise

    def execute(
        self,
        *,
        actor: CurrentActor,
        request_id: str,
        query: str,
        arguments: dict[str, object],
    ) -> ToolExecutionResult:
        document_id = arguments.get("document_id")
        if not isinstance(document_id, str) or not document_id.strip():
            raise ValueError("Google Drive read tool requires document_id.")
        try:
            document_uuid = UUID(document_id)
        except ValueError:
            raise ValueError(
                f"Invalid document_id '{document_id}'. Pass the document_id UUID from a prior search result, not an ID from a source_url."
            )
        citation_index = arguments.get("citation_index", 1)
        resolved_citation_index = citation_index if isinstance(citation_index, int) and citation_index > 0 else 1
        live_context = self.read_document(
            document_id=document_uuid,
            principal_ids=tuple(actor.principal_ids),
            actor=actor,
            request_id=request_id,
            query=query,
            citation_index=resolved_citation_index,
        )
        return ToolExecutionResult(
            live_context=live_context,
            live_contexts=(live_context,),
            document_id=document_uuid,
            title=live_context.title,
            source_url=live_context.source_url,
            result_summary=f"Read live Google Drive content for {live_context.title}.",
        )
    def _load_authorized_document(
        self,
        *,
        document_id: UUID,
        principal_ids: list[str] | tuple[str, ...],
    ) -> AuthorizedGoogleDriveDocument:
        if not principal_ids:
            raise ValueError("Principal IDs are required for Google Drive live reads.")

        row = (
            self.session.execute(
                select(SourceDocument, Connector, ConnectorCredential)
                .join(Connector, Connector.id == SourceDocument.connector_id)
                .join(ConnectorCredential, ConnectorCredential.connector_id == Connector.id)
                .join(DocumentChunk, DocumentChunk.document_id == SourceDocument.id)
                .where(SourceDocument.id == document_id)
                .where(SourceDocument.status == DocumentStatus.ACTIVE)
                .where(Connector.connector_type == "google_drive")
                .where(DocumentChunk.allowed_principal_ids.overlap(list(principal_ids)))
                .limit(1)
            )
            .first()
        )
        if row is None:
            raise ValueError("Authorized Google Drive document was not found.")

        source_document, connector, credential = row
        return AuthorizedGoogleDriveDocument(
            connector_id=connector.id,
            document_id=source_document.id,
            external_id=source_document.external_id,
            title=source_document.title,
            source_url=source_document.source_url,
            mime_type=source_document.mime_type,
            connector_config=dict(connector.config_json or {}),
            credential_auth_kind=credential.auth_kind,
            credential_env_ref=credential.env_ref,
            credential_value=getattr(credential, "value", None),
        )

    def _resolve_access_token(self, *, document: AuthorizedGoogleDriveDocument) -> str:
        if document.credential_auth_kind == "oauth_refresh_token":
            refresh_token = document.credential_value or document.credential_env_ref
            if not isinstance(refresh_token, str) or not refresh_token.strip():
                raise ValueError("Google Drive connector is missing credential metadata.")
            token_bundle = refresh_google_drive_access_token(
                settings=get_settings(),
                refresh_token=refresh_token,
            )
            return token_bundle.access_token

        secret_value = document.credential_value
        if secret_value is None:
            if not document.credential_env_ref:
                raise ValueError("Google Drive connector is missing credential metadata.")
            secret_value = self.secret_resolver.resolve(document.credential_env_ref)
        if document.credential_auth_kind != "service_account":
            return secret_value

        service_account_payload = decode_service_account_secret(
            secret_value,
            invalid_json_message="Service account credentials must be stored as JSON.",
            invalid_type_message="Service account credentials must decode to a JSON object.",
            exception_factory=ValueError,
        )
        token_url = _normalize_optional_string(service_account_payload.get("token_uri")) or "https://oauth2.googleapis.com/token"
        client_email = require_service_account_field(
            service_account_payload,
            "client_email",
            normalize_string=_normalize_optional_string,
            missing_field_message="Service account credentials are missing required field {key!r}.",
            exception_factory=ValueError,
        )
        private_key = require_service_account_field(
            service_account_payload,
            "private_key",
            normalize_string=_normalize_optional_string,
            missing_field_message="Service account credentials are missing required field {key!r}.",
            exception_factory=ValueError,
        )
        delegated_user_email = _resolve_config_string(document.connector_config.get("delegated_user_email"))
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
        }
        if delegated_user_email:
            claims["sub"] = delegated_user_email

        assertion = jwt.encode(claims, private_key, algorithm="RS256")
        response = self.transport.request(
            method="POST",
            url=token_url,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
            body=urlencode(
                {
                    "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                    "assertion": assertion,
                }
            ).encode("utf-8"),
            timeout_seconds=self.request_timeout_seconds,
        )
        if response.status_code >= 400:
            raise ValueError(f"Google service account token exchange failed with status={response.status_code}.")
        payload = _decode_json_response(response.body)
        access_token = _normalize_optional_string(payload.get("access_token"))
        if access_token is None:
            raise ValueError("Google service account token response did not include access_token.")
        return access_token

    def _fetch_document_content(
        self,
        *,
        document: AuthorizedGoogleDriveDocument,
        access_token: str,
    ) -> GoogleDriveLiveReadContent:
        mime_type = document.mime_type or ""
        if mime_type == "application/vnd.google-apps.folder":
            return self._fetch_google_drive_folder_text(document=document, access_token=access_token)
        if mime_type == "application/vnd.google-apps.document":
            return self._fetch_google_doc_text(file_id=document.external_id, access_token=access_token)
        if mime_type == "application/vnd.google-apps.spreadsheet":
            return self._fetch_google_sheet_text(file_id=document.external_id, access_token=access_token)
        if mime_type == "application/pdf":
            return self._fetch_drive_pdf_text(file_id=document.external_id, access_token=access_token)
        if mime_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
            return self._fetch_drive_docx_text(file_id=document.external_id, access_token=access_token)
        if mime_type.startswith("text/") or mime_type in {"application/json", "application/xml", "application/yaml"}:
            return self._fetch_drive_media_text(file_id=document.external_id, access_token=access_token)
        raise ValueError(f"Unsupported Google Drive live-read mime type: {mime_type or 'unknown'}.")

    def _fetch_google_drive_folder_text(
        self,
        *,
        document: AuthorizedGoogleDriveDocument,
        access_token: str,
    ) -> GoogleDriveLiveReadContent:
        response = self.transport.request(
            method="GET",
            url=f"https://www.googleapis.com/drive/v3/files/{document.external_id}",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            },
            query={"fields": "id,name,mimeType,webViewLink,parents"},
            timeout_seconds=self.request_timeout_seconds,
        )
        if response.status_code >= 400:
            raise ValueError(f"Google Drive folder metadata fetch failed with status={response.status_code}.")

        payload = _decode_json_response(response.body)
        folder_name = _normalize_optional_string(payload.get("name")) or document.title
        folder_url = _normalize_optional_string(payload.get("webViewLink")) or document.source_url
        parent_ids = _read_string_list(payload.get("parents"))

        lines = [
            f"Folder: {folder_name}",
            "Type: Google Drive folder",
            "Live read returned folder metadata because folders do not expose exportable file content.",
        ]
        if parent_ids:
            lines.append(f"Parent IDs: {', '.join(parent_ids)}")
        if folder_url:
            lines.append(f"Source URL: {folder_url}")
        return GoogleDriveLiveReadContent(
            raw_content="\n".join(lines).strip(),
            evidence_metadata={},
        )

    def _fetch_google_doc_text(self, *, file_id: str, access_token: str) -> GoogleDriveLiveReadContent:
        response = self.transport.request(
            method="GET",
            url=f"https://www.googleapis.com/drive/v3/files/{file_id}/export",
            headers={"Authorization": f"Bearer {access_token}"},
            query={"mimeType": "text/plain"},
            timeout_seconds=self.request_timeout_seconds,
        )
        if response.status_code >= 400:
            raise ValueError(f"Google Doc export failed with status={response.status_code}.")
        return GoogleDriveLiveReadContent(
            raw_content=response.body.decode("utf-8", errors="ignore").strip(),
            evidence_metadata={},
        )

    def _fetch_drive_media_text(self, *, file_id: str, access_token: str) -> GoogleDriveLiveReadContent:
        response = self.transport.request(
            method="GET",
            url=f"https://www.googleapis.com/drive/v3/files/{file_id}",
            headers={"Authorization": f"Bearer {access_token}"},
            query={"alt": "media"},
            timeout_seconds=self.request_timeout_seconds,
        )
        if response.status_code >= 400:
            raise ValueError(f"Google Drive media fetch failed with status={response.status_code}.")
        return GoogleDriveLiveReadContent(
            raw_content=response.body.decode("utf-8", errors="ignore").strip(),
            evidence_metadata={},
        )

    def _fetch_drive_pdf_text(self, *, file_id: str, access_token: str) -> GoogleDriveLiveReadContent:
        response = self.transport.request(
            method="GET",
            url=f"https://www.googleapis.com/drive/v3/files/{file_id}",
            headers={"Authorization": f"Bearer {access_token}"},
            query={"alt": "media"},
            timeout_seconds=self.request_timeout_seconds,
        )
        if response.status_code >= 400:
            raise ValueError(f"Google Drive media fetch failed with status={response.status_code}.")
        extraction = _extract_pdf_text_with_fallback(
            response.body,
            max_ocr_file_size_bytes=self.max_pdf_ocr_file_size_bytes,
            max_ocr_pages=self.max_pdf_ocr_pages,
            ocr_timeout_seconds=self.pdf_ocr_timeout_seconds,
        )
        return GoogleDriveLiveReadContent(
            raw_content=extraction.text,
            evidence_metadata={
                "pdf_text_source": extraction.text_source,
                "pdf_empty_reason": extraction.empty_reason,
                "pdf_page_count": extraction.page_count,
                "pdf_file_size_bytes": extraction.file_size_bytes,
                "pdf_ocr_attempted": extraction.ocr_attempted,
                "pdf_ocr_status": extraction.ocr_status,
                "pdf_ocr_error": extraction.ocr_error,
            },
        )

    def _fetch_drive_docx_text(self, *, file_id: str, access_token: str) -> GoogleDriveLiveReadContent:
        response = self.transport.request(
            method="GET",
            url=f"https://www.googleapis.com/drive/v3/files/{file_id}",
            headers={"Authorization": f"Bearer {access_token}"},
            query={"alt": "media"},
            timeout_seconds=self.request_timeout_seconds,
        )
        if response.status_code >= 400:
            raise ValueError(f"Google Drive media fetch failed with status={response.status_code}.")
        return GoogleDriveLiveReadContent(
            raw_content=_extract_docx_text(response.body),
            evidence_metadata={},
        )

    def _fetch_google_sheet_text(self, *, file_id: str, access_token: str) -> GoogleDriveLiveReadContent:
        metadata_response = self.transport.request(
            method="GET",
            url=f"https://sheets.googleapis.com/v4/spreadsheets/{file_id}",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            },
            query={"fields": "sheets.properties(title,index)"},
            timeout_seconds=self.request_timeout_seconds,
        )
        if metadata_response.status_code >= 400:
            return self._fetch_google_sheet_export_text(file_id=file_id, access_token=access_token)

        metadata_payload = _decode_json_response(metadata_response.body)
        sheets = metadata_payload.get("sheets") or []
        if not isinstance(sheets, list):
            return self._fetch_google_sheet_export_text(file_id=file_id, access_token=access_token)

        sheet_titles: list[str] = []
        for sheet in sorted(sheets, key=_google_sheet_sort_key):
            if len(sheet_titles) >= self.max_sheet_count:
                break
            if not isinstance(sheet, dict):
                continue
            properties = sheet.get("properties")
            if not isinstance(properties, dict):
                continue
            title = _normalize_optional_string(properties.get("title"))
            if title:
                sheet_titles.append(title)
        if not sheet_titles:
            return self._fetch_google_sheet_export_text(file_id=file_id, access_token=access_token)

        values_response = self.transport.request(
            method="GET",
            url=f"https://sheets.googleapis.com/v4/spreadsheets/{file_id}/values:batchGet",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            },
            query={
                "majorDimension": "ROWS",
                "ranges": [_build_google_sheet_range(title) for title in sheet_titles],
            },
            timeout_seconds=self.request_timeout_seconds,
        )
        if values_response.status_code >= 400:
            return self._fetch_google_sheet_export_text(file_id=file_id, access_token=access_token)

        values_payload = _decode_json_response(values_response.body)
        value_ranges = values_payload.get("valueRanges") or []
        if not isinstance(value_ranges, list):
            return self._fetch_google_sheet_export_text(file_id=file_id, access_token=access_token)

        rendered_sheets: list[str] = []
        for value_range in value_ranges:
            if not isinstance(value_range, dict):
                continue
            range_name = _normalize_optional_string(value_range.get("range"))
            title = _extract_google_sheet_title_from_range(range_name) or "Sheet"
            rows = value_range.get("values") or []
            if not isinstance(rows, list):
                continue

            rendered_rows: list[str] = []
            for row_index, row in enumerate(rows):
                if row_index >= self.max_rows_per_sheet:
                    rendered_rows.append(f"...truncated after {self.max_rows_per_sheet} rows")
                    break
                if not isinstance(row, list):
                    continue
                cells = [str(cell).strip() for cell in row[: self.max_cells_per_row]]
                if not any(cells):
                    continue
                rendered_rows.append(" | ".join(cells))

            if rendered_rows:
                rendered_sheets.append("\n".join([f"Sheet: {title}", *rendered_rows]))

        if not rendered_sheets:
            return self._fetch_google_sheet_export_text(file_id=file_id, access_token=access_token)
        return GoogleDriveLiveReadContent(
            raw_content="\n\n".join(rendered_sheets).strip(),
            evidence_metadata={},
        )

    def _fetch_google_sheet_export_text(self, *, file_id: str, access_token: str) -> GoogleDriveLiveReadContent:
        response = self.transport.request(
            method="GET",
            url=f"https://www.googleapis.com/drive/v3/files/{file_id}/export",
            headers={"Authorization": f"Bearer {access_token}"},
            query={"mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
            timeout_seconds=self.request_timeout_seconds,
        )
        if response.status_code >= 400:
            raise ValueError(f"Google Sheet export failed with status={response.status_code}.")
        return GoogleDriveLiveReadContent(
            raw_content=_truncate_content(
                _render_google_sheet_xlsx_export(response.body),
                max_characters=self.max_content_characters,
            ),
            evidence_metadata={},
        )


def _resolve_config_string(value: object) -> str | None:
    try:
        return resolve_string_value(value)
    except ConfigReferenceError:
        return None

def _decode_json_response(body: bytes) -> dict[str, Any]:
    payload = json.loads(body.decode("utf-8")) if body else {}
    if not isinstance(payload, dict):
        raise ValueError("Google API response must be a JSON object.")
    return payload


def _normalize_optional_string(value: object) -> str | None:
    if value is None:
        return None
    normalized = str(value).strip()
    return normalized or None


def _truncate_content(content: str, *, max_characters: int) -> str:
    collapsed = content.strip()
    if len(collapsed) <= max_characters:
        return collapsed
    return f"{collapsed[: max_characters - 3].rstrip()}..."


def _format_google_drive_live_evidence(
    *,
    title: str,
    source_url: str | None,
    mime_type: str | None,
    raw_content: str,
    evidence_metadata: dict[str, Any] | None = None,
) -> str:
    metadata = evidence_metadata or {}
    sections = [
        "Structured Google Drive evidence:",
        f"Title: {title}",
        f"MIME type: {mime_type or 'unknown'}",
    ]

    pdf_text_source = _normalize_optional_string(metadata.get("pdf_text_source"))
    if mime_type == "application/pdf" and pdf_text_source:
        sections.append(f"Text source: {_describe_pdf_text_source(pdf_text_source)}")

    normalized_content = raw_content.strip()
    if not normalized_content:
        sections.append("Evidence excerpt:")
        if mime_type == "application/pdf":
            sections.append(_format_empty_pdf_evidence(metadata))
        else:
            sections.append("No live content was returned.")
        return "\n".join(sections).strip()

    if mime_type == "application/vnd.google-apps.spreadsheet":
        sections.extend(_format_google_sheet_evidence_sections(normalized_content))
        return "\n".join(sections).strip()

    if mime_type == "application/vnd.google-apps.folder":
        sections.append("Folder metadata:")
        sections.append(normalized_content)
        return "\n".join(sections).strip()

    sections.append("Evidence excerpt:")
    sections.append(_truncate_content(normalized_content, max_characters=4000))
    return "\n".join(sections).strip()


def _format_google_sheet_evidence_sections(content: str) -> list[str]:
    lines = [line.rstrip() for line in content.splitlines()]
    sheet_titles = [line.split(":", 1)[1].strip() for line in lines if line.startswith("Sheet:")]
    sections = [
        "Spreadsheet summary:",
        f"Sheets included: {', '.join(sheet_titles) if sheet_titles else 'unknown'}",
        "Sheet excerpts:",
    ]
    sections.append(_truncate_content(content, max_characters=4000))
    return sections


def _extract_pdf_text(content: bytes) -> str:
    extracted_text, _ = _extract_pdf_text_and_page_count(content)
    return extracted_text


def _extract_pdf_text_and_page_count(content: bytes) -> tuple[str, int]:
    try:
        reader = PdfReader(BytesIO(content))
    except Exception as exc:
        raise ValueError("Invalid PDF document payload.") from exc

    pages: list[str] = []
    try:
        reader_pages = list(reader.pages)
        for page in reader_pages:
            extracted = page.extract_text() or ""
            normalized = extracted.strip()
            if normalized:
                pages.append(normalized)
    except Exception as exc:
        raise ValueError("Failed to extract PDF text content.") from exc

    return "\n\n".join(pages).strip(), len(reader_pages)


def _extract_pdf_text_with_fallback(
    content: bytes,
    *,
    max_ocr_file_size_bytes: int,
    max_ocr_pages: int,
    ocr_timeout_seconds: float,
) -> PdfTextExtractionResult:
    extracted_text, page_count = _extract_pdf_text_and_page_count(content)
    file_size_bytes = len(content)
    if extracted_text:
        return PdfTextExtractionResult(
            text=extracted_text,
            text_source="embedded_pdf_text",
            page_count=page_count,
            file_size_bytes=file_size_bytes,
            ocr_attempted=False,
            ocr_status="not_needed",
        )

    base_result = {
        "text": "",
        "text_source": "no_extractable_text",
        "page_count": page_count,
        "file_size_bytes": file_size_bytes,
        "empty_reason": "no_text_layer",
    }
    if file_size_bytes > max_ocr_file_size_bytes:
        return PdfTextExtractionResult(
            **base_result,
            ocr_attempted=False,
            ocr_status="skipped_file_size_limit",
        )
    if page_count > max_ocr_pages:
        return PdfTextExtractionResult(
            **base_result,
            ocr_attempted=False,
            ocr_status="skipped_page_limit",
        )

    try:
        ocr_output = _run_pdf_ocr_fallback(content, timeout_seconds=ocr_timeout_seconds)
    except PdfOcrUnavailableError as exc:
        return PdfTextExtractionResult(
            **base_result,
            ocr_attempted=False,
            ocr_status="dependency_unavailable",
            ocr_error=str(exc),
        )
    except PdfOcrTimeoutError as exc:
        return PdfTextExtractionResult(
            **base_result,
            ocr_attempted=True,
            ocr_status="timed_out",
            ocr_error=str(exc),
        )
    except PdfOcrFailedError as exc:
        return PdfTextExtractionResult(
            **base_result,
            ocr_attempted=True,
            ocr_status="failed",
            ocr_error=str(exc),
        )

    try:
        ocr_text = _extract_pdf_text(ocr_output)
    except ValueError as exc:
        return PdfTextExtractionResult(
            **base_result,
            ocr_attempted=True,
            ocr_status="failed",
            ocr_error=str(exc),
        )

    if ocr_text:
        return PdfTextExtractionResult(
            text=ocr_text,
            text_source="ocr_fallback",
            page_count=page_count,
            file_size_bytes=file_size_bytes,
            ocr_attempted=True,
            ocr_status="succeeded",
        )

    return PdfTextExtractionResult(
        **base_result,
        ocr_attempted=True,
        ocr_status="succeeded_no_text",
    )


def _run_pdf_ocr_fallback(content: bytes, *, timeout_seconds: float) -> bytes:
    command = shutil.which("ocrmypdf")
    if command is None:
        raise PdfOcrUnavailableError("Local OCR dependencies are unavailable.")

    with TemporaryDirectory(prefix="data-genie-pdf-ocr-") as temp_dir:
        input_path = f"{temp_dir}/input.pdf"
        output_path = f"{temp_dir}/output.pdf"
        with open(input_path, "wb") as input_file:
            input_file.write(content)

        try:
            result = subprocess.run(
                [
                    command,
                    "--force-ocr",
                    input_path,
                    output_path,
                ],
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise PdfOcrTimeoutError(f"Local OCR fallback timed out after {timeout_seconds:g} seconds.") from exc

        if result.returncode != 0:
            debug_output = _truncate_content(
                "\n".join(part.strip() for part in [result.stderr, result.stdout] if part and part.strip()),
                max_characters=240,
            )
            detail = debug_output or "OCRmyPDF exited with a non-zero status."
            raise PdfOcrFailedError(f"Local OCR fallback failed. {detail}")

        try:
            with open(output_path, "rb") as output_file:
                return output_file.read()
        except OSError as exc:
            raise PdfOcrFailedError("Local OCR fallback did not produce an output PDF.") from exc


def _describe_pdf_text_source(text_source: str) -> str:
    if text_source == "embedded_pdf_text":
        return "Embedded PDF text"
    if text_source == "ocr_fallback":
        return "OCR fallback (OCRmyPDF)"
    return "No extractable text"


def _format_empty_pdf_evidence(metadata: dict[str, Any]) -> str:
    status = _normalize_optional_string(metadata.get("pdf_ocr_status")) or "unknown"
    if status == "dependency_unavailable":
        return (
            "PDF fetched successfully, but no embedded text layer was found. "
            "OCR fallback was skipped because local OCR dependencies are unavailable."
        )
    if status == "skipped_file_size_limit":
        return (
            "PDF fetched successfully, but no embedded text layer was found. "
            "OCR fallback was skipped because the file exceeded the synchronous live-read size limit."
        )
    if status == "skipped_page_limit":
        return (
            "PDF fetched successfully, but no embedded text layer was found. "
            "OCR fallback was skipped because the file exceeded the synchronous live-read page limit."
        )
    if status == "timed_out":
        return (
            "PDF fetched successfully, but no embedded text layer was found. "
            "OCR fallback timed out before it could produce extractable text."
        )
    if status == "failed":
        return (
            "PDF fetched successfully, but no embedded text layer was found. "
            "OCR fallback failed locally before extractable text could be produced."
        )
    if status == "succeeded_no_text":
        return (
            "PDF fetched successfully, but no embedded text layer was found. "
            "OCR fallback completed, but still did not produce extractable text."
        )
    return "PDF fetched successfully, but no extractable text was found."


def _google_sheet_sort_key(sheet: dict[str, Any]) -> int:
    properties = sheet.get("properties")
    if not isinstance(properties, dict):
        return 0
    index = properties.get("index")
    return index if isinstance(index, int) else 0


def _build_google_sheet_range(title: str) -> str:
    escaped_title = title.replace("'", "''")
    return f"'{escaped_title}'"


def _extract_google_sheet_title_from_range(range_name: str | None) -> str | None:
    normalized_range = _normalize_optional_string(range_name)
    if normalized_range is None:
        return None
    if normalized_range.startswith("'"):
        closing_index = normalized_range.find("'", 1)
        if closing_index > 0:
            return normalized_range[1:closing_index].replace("''", "'")
    if "!" in normalized_range:
        return normalized_range.split("!", 1)[0]
    return normalized_range


_XML_NS = {
    "main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "doc_rel": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "word": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
}


def _extract_docx_text(content: bytes) -> str:
    try:
        with ZipFile(BytesIO(content)) as archive:
            document_root = ElementTree.fromstring(archive.read("word/document.xml"))
    except (BadZipFile, ElementTree.ParseError, KeyError, ValueError) as exc:
        raise ValueError("Invalid DOCX document payload.") from exc

    paragraphs: list[str] = []
    for paragraph in document_root.findall(".//word:p", _XML_NS):
        text_parts: list[str] = []
        for node in paragraph.iter():
            if node.tag == f"{{{_XML_NS['word']}}}t":
                text_parts.append(node.text or "")
            elif node.tag in {
                f"{{{_XML_NS['word']}}}tab",
                f"{{{_XML_NS['word']}}}br",
                f"{{{_XML_NS['word']}}}cr",
            }:
                text_parts.append("\n" if node.tag != f"{{{_XML_NS['word']}}}tab" else "\t")

        paragraph_text = "".join(text_parts).strip()
        if paragraph_text:
            paragraphs.append(paragraph_text)

    return "\n\n".join(paragraphs).strip()


def _render_google_sheet_xlsx_export(content: bytes) -> str:
    try:
        with ZipFile(BytesIO(content)) as archive:
            shared_strings = _read_xlsx_shared_strings(archive)
            sheets = _read_xlsx_sheet_entries(archive)
            rendered_sheets: list[str] = []
            for title, worksheet_path in sheets:
                rendered_rows = _read_xlsx_rows(
                    archive,
                    worksheet_path=worksheet_path,
                    shared_strings=shared_strings,
                )
                if rendered_rows:
                    rendered_sheets.append("\n".join([f"Sheet: {title}", *rendered_rows]))
    except (BadZipFile, ElementTree.ParseError, KeyError, ValueError) as exc:
        raise ValueError("Invalid XLSX spreadsheet export payload.") from exc

    if not rendered_sheets:
        return ""
    return "\n\n".join(rendered_sheets).strip()


def _read_xlsx_shared_strings(archive: ZipFile) -> list[str]:
    try:
        payload = archive.read("xl/sharedStrings.xml")
    except KeyError:
        return []

    root = ElementTree.fromstring(payload)
    values: list[str] = []
    for node in root.findall("main:si", _XML_NS):
        text_parts = [part.text or "" for part in node.findall(".//main:t", _XML_NS)]
        values.append("".join(text_parts))
    return values


def _read_xlsx_sheet_entries(archive: ZipFile) -> list[tuple[str, str]]:
    workbook_root = ElementTree.fromstring(archive.read("xl/workbook.xml"))
    rels_root = ElementTree.fromstring(archive.read("xl/_rels/workbook.xml.rels"))

    relationship_targets: dict[str, str] = {}
    for relationship in rels_root.findall("rel:Relationship", _XML_NS):
        relationship_id = _normalize_optional_string(relationship.get("Id"))
        target = _normalize_optional_string(relationship.get("Target"))
        if relationship_id and target:
            relationship_targets[relationship_id] = target

    sheets: list[tuple[str, str, int]] = []
    for index, sheet in enumerate(workbook_root.findall("main:sheets/main:sheet", _XML_NS)):
        title = _normalize_optional_string(sheet.get("name"))
        relationship_id = _normalize_optional_string(sheet.get(f"{{{_XML_NS['doc_rel']}}}id"))
        if not title or not relationship_id:
            continue
        target = relationship_targets.get(relationship_id)
        if not target:
            continue
        worksheet_path = target.removeprefix("/xl/")
        if not worksheet_path.startswith("xl/"):
            worksheet_path = f"xl/{worksheet_path.removeprefix('/')}"
        sheets.append((title, worksheet_path, index))

    return [(title, worksheet_path) for title, worksheet_path, _ in sheets]


def _read_xlsx_rows(
    archive: ZipFile,
    *,
    worksheet_path: str,
    shared_strings: list[str],
) -> list[str]:
    worksheet_root = ElementTree.fromstring(archive.read(worksheet_path))
    rendered_rows: list[str] = []
    for row in worksheet_root.findall("main:sheetData/main:row", _XML_NS):
        cells: list[str] = []
        for cell in row.findall("main:c", _XML_NS):
            cells.append(_read_xlsx_cell_value(cell, shared_strings=shared_strings).strip())
        if any(cells):
            rendered_rows.append(" | ".join(cells))
    return rendered_rows


def _read_xlsx_cell_value(cell: ElementTree.Element, *, shared_strings: list[str]) -> str:
    cell_type = _normalize_optional_string(cell.get("t"))
    if cell_type == "inlineStr":
        text_parts = [part.text or "" for part in cell.findall(".//main:t", _XML_NS)]
        return "".join(text_parts)

    value_node = cell.find("main:v", _XML_NS)
    value = "" if value_node is None or value_node.text is None else value_node.text
    if cell_type == "s":
        try:
            index = int(value.strip())
        except ValueError:
            return ""
        if 0 <= index < len(shared_strings):
            return shared_strings[index]
        return ""
    if cell_type == "b":
        return "TRUE" if value == "1" else "FALSE"
    return value
