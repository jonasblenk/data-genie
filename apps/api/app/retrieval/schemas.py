from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, Field

from data_genie_plugin_base import ConnectorType


class RetrievalQueryRequest(BaseModel):
    query: str = Field(min_length=2, max_length=2000)
    limit: int = Field(default=5, ge=1, le=100)
    connector_types: list[ConnectorType] = Field(default_factory=list)
    lexical_enabled: bool = True


class RetrievalCitation(BaseModel):
    document_id: UUID
    chunk_id: UUID
    connector_type: ConnectorType
    title: str
    source_url: str | None
    citation_text: str | None
    path: str | None = None


class RetrievalResult(BaseModel):
    score: int
    snippet: str
    citation: RetrievalCitation


class RetrievalResponse(BaseModel):
    query: str
    results: list[RetrievalResult]
