from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from data_genie_plugin_base import ConnectorType


@dataclass(frozen=True, slots=True)
class RetrievedChunkCandidate:
    chunk_id: UUID
    document_id: UUID
    connector_type: ConnectorType
    title: str
    source_url: str | None
    citation_text: str | None
    content: str
    allowed_principal_ids: tuple[str, ...]
    source_updated_at: datetime | None
    chunk_index: int
    connector_id: UUID = field(default_factory=lambda: UUID(int=0))
    document_metadata: dict[str, object] = field(default_factory=dict)
    chunk_metadata: dict[str, object] = field(default_factory=dict)
    vector_distance: float | None = None
    vector_rank: int | None = None
    lexical_rank: int | None = None


@dataclass(frozen=True, slots=True)
class RetrievalSearchHit:
    document_id: UUID
    chunk_id: UUID
    connector_type: ConnectorType
    title: str
    source_url: str | None
    citation_text: str | None
    snippet: str
    score: int
    path: str | None = None


@dataclass(frozen=True, slots=True)
class ScoredRetrievalCandidate:
    candidate: RetrievedChunkCandidate
    matched_terms: tuple[str, ...]
    raw_score: int
    score: int
    first_stage_rank: int
    rerank_score: int
