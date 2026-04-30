from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Any

from llama_index.core import Document
from llama_index.core.ingestion import IngestionPipeline
from llama_index.core.node_parser import SentenceSplitter
from llama_index.core.schema import MetadataMode

from app.normalizers import NormalizedSourceDocument
from data_genie_plugin_base import ConnectorType
from data_genie_plugin_base.worker_runtime import get_plugin_registry

_TABULAR_MIME_TYPES = {
    "application/vnd.google-apps.spreadsheet",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "text/csv",
}
_GOOGLE_DRIVE_DEFAULT_CHUNKING: dict[str, object] = {
    "mime_type_overrides": {
        "text/csv": {"chunk_size": 80, "chunk_overlap": 0},
        "application/vnd.google-apps.spreadsheet": {"chunk_size": 80, "chunk_overlap": 0},
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {
            "chunk_size": 80,
            "chunk_overlap": 0,
        },
        "application/vnd.ms-excel": {"chunk_size": 80, "chunk_overlap": 0},
    }
}
_TABULAR_TITLE_SUFFIXES = (".csv", ".tsv")
_TABULAR_ROW_OVERLAP = 3
DEFAULT_CHUNK_SIZE = 512
DEFAULT_CHUNK_OVERLAP = 64


@dataclass(frozen=True, slots=True)
class ChunkCandidate:
    source_document_id: str
    connector_type: ConnectorType
    chunk_id: str
    chunk_index: int
    content: str
    content_hash: str
    citation_text: str
    source_url: str | None
    mime_type: str | None
    allowed_principal_ids: tuple[str, ...]
    metadata: dict[str, Any]
    embedding_model: str | None = None
    embedding: tuple[float, ...] | None = None


def build_documents(normalized_documents: list[NormalizedSourceDocument]) -> list[Document]:
    return [
        Document(
            text=document.text,
            doc_id=document.source_document_id,
            metadata={
                "source_document_id": document.source_document_id,
            },
        )
        for document in normalized_documents
    ]


def build_ingestion_pipeline(*, chunk_size: int = 512, chunk_overlap: int = 64) -> IngestionPipeline:
    return IngestionPipeline(
        transformations=[
            SentenceSplitter(
                chunk_size=chunk_size,
                chunk_overlap=chunk_overlap,
                paragraph_separator="\n\n",
            )
        ]
    )


def generate_chunk_candidates(
    normalized_documents: list[NormalizedSourceDocument],
    *,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
    chunking_config: dict[str, object] | None = None,
) -> list[ChunkCandidate]:
    chunks: list[ChunkCandidate] = []
    for document in normalized_documents:
        plugin = get_plugin_registry().get_by_connector_type(document.connector_type)
        resolved_chunk_size, resolved_chunk_overlap = _resolve_chunking_for_document(
            document,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            chunking_config=chunking_config,
        )
        chunk_bodies = (
            _build_tabular_chunk_bodies(document, chunk_size=resolved_chunk_size)
            if _should_use_tabular_chunking(document)
            else _build_sentence_chunk_bodies(
                document,
                chunk_size=resolved_chunk_size,
                chunk_overlap=resolved_chunk_overlap,
            )
        )
        chunks.extend(_build_chunk_candidates_for_document(document, chunk_bodies=chunk_bodies, plugin=plugin))
    return chunks


def _read_path_text(metadata: dict[str, Any]) -> str | None:
    path_text = metadata.get("path_text")
    if isinstance(path_text, str):
        normalized_path_text = path_text.strip()
        return normalized_path_text or None
    return None


def _build_sentence_chunk_bodies(
    document: NormalizedSourceDocument,
    *,
    chunk_size: int,
    chunk_overlap: int,
) -> list[str]:
    pipeline = build_ingestion_pipeline(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    nodes = pipeline.run(documents=build_documents([document]))
    return [
        node.get_content(metadata_mode=MetadataMode.NONE).strip()
        for node in nodes
        if node.get_content(metadata_mode=MetadataMode.NONE).strip()
    ]


def _build_tabular_chunk_bodies(
    document: NormalizedSourceDocument,
    *,
    chunk_size: int,
) -> list[str]:
    content_body = _split_document_content_body(document.text)
    if not content_body:
        return []

    lines = [line.strip() for line in content_body.splitlines() if line.strip()]
    if not lines:
        return []

    chunk_bodies: list[str] = []
    segment_header: str | None = None
    segment_rows: list[str] = []

    def flush_segment() -> None:
        nonlocal segment_rows
        if not segment_rows:
            return
        chunk_bodies.extend(
            _build_tabular_segment_chunk_bodies(
                segment_rows,
                chunk_size=chunk_size,
                segment_header=segment_header,
            )
        )
        segment_rows = []

    for line in lines:
        if line.startswith("Sheet: "):
            flush_segment()
            segment_header = line
            continue
        segment_rows.append(line)

    flush_segment()
    return chunk_bodies


def _build_tabular_segment_chunk_bodies(
    rows: list[str],
    *,
    chunk_size: int,
    segment_header: str | None,
) -> list[str]:
    if not rows:
        return []

    char_budget = max(chunk_size * 6, 240)
    header_row = rows[0] if _looks_tabular_header_row(rows[0]) else None
    data_rows = rows[1:] if header_row is not None else rows
    static_lines = [line for line in (segment_header, header_row) if line]

    if not data_rows:
        return ["\n".join(static_lines)] if static_lines else []

    chunks: list[str] = []
    cursor = 0
    while cursor < len(data_rows):
        current_rows: list[str] = []
        current_chars = sum(len(line) for line in static_lines)
        while cursor < len(data_rows):
            row = data_rows[cursor]
            row_chars = len(row)
            if current_rows and (current_chars + row_chars) > char_budget:
                break
            current_rows.append(row)
            current_chars += row_chars
            cursor += 1
        if not current_rows:
            current_rows.append(data_rows[cursor])
            cursor += 1
        chunks.append("\n".join([*static_lines, *current_rows]).strip())
        if cursor >= len(data_rows):
            break
        cursor = max(cursor - _TABULAR_ROW_OVERLAP, 0)
    return chunks


def _build_chunk_candidates_for_document(
    document: NormalizedSourceDocument,
    *,
    chunk_bodies: list[str],
    plugin,
) -> list[ChunkCandidate]:
    chunks: list[ChunkCandidate] = []
    for chunk_index, body in enumerate(chunk_bodies):
        content = plugin.format_chunk_content(
            title=document.title,
            path_text=_read_path_text(document.metadata),
            body=body,
        )
        source_document_id = document.source_document_id
        chunks.append(
            ChunkCandidate(
                source_document_id=source_document_id,
                connector_type=document.connector_type,
                chunk_id=f"{source_document_id}:{chunk_index}",
                chunk_index=chunk_index,
                content=content,
                content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
                citation_text=f"{document.title} · chunk {chunk_index + 1}",
                source_url=document.source_url,
                mime_type=document.mime_type,
                allowed_principal_ids=document.allowed_principal_ids,
                metadata={
                    **document.metadata,
                    "chunk_index": chunk_index,
                    "source_document_id": source_document_id,
                    "title": document.title,
                },
            )
        )
    return chunks


def _should_use_tabular_chunking(document: NormalizedSourceDocument) -> bool:
    mime_type = (document.mime_type or "").strip().lower()
    title = document.title.strip().lower()
    return mime_type in _TABULAR_MIME_TYPES or title.endswith(_TABULAR_TITLE_SUFFIXES)


def _resolve_chunking_for_document(
    document: NormalizedSourceDocument,
    *,
    chunk_size: int,
    chunk_overlap: int,
    chunking_config: dict[str, object] | None,
) -> tuple[int, int]:
    resolved_chunk_size = max(int(chunk_size), 1)
    resolved_chunk_overlap = max(int(chunk_overlap), 0)
    combined_chunking_config = _merge_chunking_config(
        _default_chunking_config_for_document(document),
        chunking_config,
    )
    if not combined_chunking_config:
        return resolved_chunk_size, resolved_chunk_overlap

    default_settings = combined_chunking_config.get("default")
    resolved_chunk_size, resolved_chunk_overlap = _merge_chunking_values(
        resolved_chunk_size,
        resolved_chunk_overlap,
        default_settings,
    )

    mime_type = (document.mime_type or "").strip().lower()
    if mime_type:
        mime_type_overrides = combined_chunking_config.get("mime_type_overrides")
        if isinstance(mime_type_overrides, dict):
            resolved_chunk_size, resolved_chunk_overlap = _merge_chunking_values(
                resolved_chunk_size,
                resolved_chunk_overlap,
                mime_type_overrides.get(mime_type),
            )
    return resolved_chunk_size, resolved_chunk_overlap


def _default_chunking_config_for_document(
    document: NormalizedSourceDocument,
) -> dict[str, object] | None:
    if document.connector_type == "google_drive":
        return _GOOGLE_DRIVE_DEFAULT_CHUNKING
    return None


def _merge_chunking_config(
    base_config: dict[str, object] | None,
    override_config: dict[str, object] | None,
) -> dict[str, object] | None:
    if not isinstance(base_config, dict):
        return override_config if isinstance(override_config, dict) else None
    if not isinstance(override_config, dict):
        return dict(base_config)

    merged_config: dict[str, object] = dict(base_config)
    merged_config.update(override_config)

    base_mime_type_overrides = base_config.get("mime_type_overrides")
    override_mime_type_overrides = override_config.get("mime_type_overrides")
    if isinstance(base_mime_type_overrides, dict) and isinstance(override_mime_type_overrides, dict):
        merged_config["mime_type_overrides"] = {
            **base_mime_type_overrides,
            **override_mime_type_overrides,
        }
    return merged_config


def _merge_chunking_values(
    chunk_size: int,
    chunk_overlap: int,
    raw_settings: object,
) -> tuple[int, int]:
    if not isinstance(raw_settings, dict):
        return chunk_size, chunk_overlap
    next_chunk_size = raw_settings.get("chunk_size")
    next_chunk_overlap = raw_settings.get("chunk_overlap")
    if isinstance(next_chunk_size, int):
        chunk_size = max(next_chunk_size, 1)
    if isinstance(next_chunk_overlap, int):
        chunk_overlap = max(next_chunk_overlap, 0)
    return chunk_size, chunk_overlap


def _split_document_content_body(text: str) -> str:
    marker = "\n\nContent:\n\n"
    if marker in text:
        return text.split(marker, 1)[1].strip()
    return text.strip()


def _looks_tabular_header_row(row: str) -> bool:
    return _count_tabular_columns(row) >= 2


def _count_tabular_columns(row: str) -> int:
    for delimiter in (" | ", ",", ";", "\t"):
        parts = [part.strip() for part in row.split(delimiter)]
        if len(parts) >= 2 and any(part for part in parts):
            return len(parts)
    return 0
