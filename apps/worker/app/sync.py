from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from data_genie_plugin_base import ConnectorSyncPlan, ConnectorType
from app.ingestion import (
    ChunkCandidate,
    DEFAULT_CHUNK_OVERLAP,
    DEFAULT_CHUNK_SIZE,
    generate_chunk_candidates,
)
from app.normalizers import NormalizedSourceDocument


@dataclass(frozen=True, slots=True)
class ConnectorSyncExecutionResult:
    connector_type: ConnectorType
    document_count: int
    chunk_count: int
    normalized_documents: tuple[NormalizedSourceDocument, ...]
    chunks: tuple[ChunkCandidate, ...]
    steps: tuple[str, ...]


def build_sync_plan(connector_type: ConnectorType) -> ConnectorSyncPlan:
    from data_genie_plugin_base.worker_runtime import get_plugin_registry

    return get_plugin_registry().get_by_connector_type(connector_type).build_sync_plan()


def execute_connector_sync(
    connector_type: ConnectorType,
    payloads: list[dict[str, Any]],
    *,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
    chunking_config: dict[str, object] | None = None,
) -> ConnectorSyncExecutionResult:
    from data_genie_plugin_base.worker_runtime import get_plugin_registry

    plugin = get_plugin_registry().get_by_connector_type(connector_type)
    plan = plugin.build_sync_plan()
    normalized_documents = plugin.normalize_payloads(payloads)
    chunks = generate_chunk_candidates(
        normalized_documents,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        chunking_config=chunking_config,
    )
    return ConnectorSyncExecutionResult(
        connector_type=connector_type,
        document_count=len(normalized_documents),
        chunk_count=len(chunks),
        normalized_documents=tuple(normalized_documents),
        chunks=tuple(chunks),
        steps=plan.steps,
    )
