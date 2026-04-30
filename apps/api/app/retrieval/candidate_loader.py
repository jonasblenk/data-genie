from __future__ import annotations

from collections.abc import Sequence
from time import monotonic
from typing import TYPE_CHECKING, Any, cast
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from app.auth.service import CurrentActor
from app.db.models import Connector, DocumentChunk, DocumentStatus, SourceDocument
from app.retrieval.ranking import duration_ms, normalize_query_terms
from app.retrieval.types import RetrievedChunkCandidate
from data_genie_plugin_base import ConnectorType
from data_genie_plugin_base.api_runtime import get_plugin_registry
from data_genie_plugin_base.api_runtime.base import supports_retrieval_authorization
from data_genie_plugin_base.api_runtime.types import PluginRetrievalAuthorizationResult

if TYPE_CHECKING:
    from app.retrieval.service import RetrievalService


class RetrievalCandidateLoader:
    def __init__(self, *, session: Session, retrieval_service: "RetrievalService") -> None:
        self.session = session
        self.retrieval_service = retrieval_service

    def load_candidates(
        self,
        *,
        query: str,
        query_embedding: Sequence[float] | None = None,
        principal_ids: Sequence[str],
        connector_types: Sequence[ConnectorType],
        limit: int,
        actor: CurrentActor | None = None,
        lexical_enabled: bool = True,
    ) -> list[RetrievedChunkCandidate]:
        candidates, _debug = self.load_candidates_with_debug(
            query=query,
            query_embedding=query_embedding,
            principal_ids=principal_ids,
            connector_types=connector_types,
            limit=limit,
            actor=actor,
            lexical_enabled=lexical_enabled,
        )
        return candidates

    def load_candidates_with_debug(
        self,
        *,
        query: str,
        query_embedding: Sequence[float] | None = None,
        principal_ids: Sequence[str],
        connector_types: Sequence[ConnectorType],
        limit: int,
        actor: CurrentActor | None = None,
        lexical_enabled: bool = True,
    ) -> tuple[list[RetrievedChunkCandidate], dict[str, object]]:
        query_terms = normalize_query_terms(query)
        if not query_terms or not principal_ids:
            return [], {
                "vector_query_ms": 0,
                "lexical_query_ms": 0,
                "vector_candidate_count": 0,
                "lexical_candidate_count": 0,
                "acl_debug": {
                    "reason_counts": {},
                    "allowed_count": 0,
                    "denied_count": 0,
                },
            }

        vector_candidates: list[RetrievedChunkCandidate] = []
        runtime_authorized_connector_types = self.read_runtime_authorized_connector_types(connector_types)
        vector_query_started_at = monotonic()
        try:
            vector_candidates = self.retrieval_service._load_vector_candidates(
                query_embedding=query_embedding or (),
                principal_ids=principal_ids,
                connector_types=connector_types,
                runtime_authorized_connector_types=runtime_authorized_connector_types,
                limit=limit,
            )
        except (ProgrammingError, OperationalError):
            vector_candidates = []
        vector_query_ms = duration_ms(vector_query_started_at)

        lexical_candidates: list[RetrievedChunkCandidate] = []
        lexical_query_ms = 0
        if lexical_enabled:
            lexical_query_started_at = monotonic()
            lexical_candidates = self.retrieval_service._load_lexical_candidates(
                query_terms=query_terms,
                principal_ids=principal_ids,
                connector_types=connector_types,
                runtime_authorized_connector_types=runtime_authorized_connector_types,
                limit=limit,
            )
            lexical_query_ms = duration_ms(lexical_query_started_at)
        merged_candidates = self.retrieval_service._merge_candidates(
            vector_candidates=vector_candidates,
            lexical_candidates=lexical_candidates,
        )
        authorized_candidates, acl_debug = self.retrieval_service._authorize_candidates(
            merged_candidates,
            principal_ids=principal_ids,
            actor=actor,
        )
        return (
            authorized_candidates,
            {
                "vector_query_ms": vector_query_ms,
                "lexical_query_ms": lexical_query_ms,
                "vector_candidate_count": len(vector_candidates),
                "lexical_candidate_count": len(lexical_candidates),
                "acl_debug": acl_debug,
            },
        )

    def load_vector_candidates(
        self,
        *,
        query_embedding: Sequence[float],
        principal_ids: Sequence[str],
        connector_types: Sequence[ConnectorType],
        runtime_authorized_connector_types: Sequence[ConnectorType],
        limit: int,
    ) -> list[RetrievedChunkCandidate]:
        if not query_embedding:
            return []

        distance = DocumentChunk.embedding.cosine_distance(list(query_embedding))
        statement = (
            select(
                DocumentChunk.id.label("chunk_id"),
                SourceDocument.id.label("document_id"),
                Connector.id.label("connector_id"),
                Connector.connector_type.label("connector_type"),
                SourceDocument.title.label("title"),
                SourceDocument.source_url.label("source_url"),
                DocumentChunk.citation_text.label("citation_text"),
                DocumentChunk.content.label("content"),
                DocumentChunk.allowed_principal_ids.label("allowed_principal_ids"),
                SourceDocument.metadata_json.label("document_metadata"),
                DocumentChunk.metadata_json.label("chunk_metadata"),
                SourceDocument.source_updated_at.label("source_updated_at"),
                DocumentChunk.chunk_index.label("chunk_index"),
                distance.label("vector_distance"),
            )
            .join(SourceDocument, SourceDocument.id == DocumentChunk.document_id)
            .join(Connector, Connector.id == SourceDocument.connector_id)
            .where(SourceDocument.status == DocumentStatus.ACTIVE)
            .where(DocumentChunk.embedding.is_not(None))
            .where(
                self.build_principal_prefilter_clause(
                    principal_ids=principal_ids,
                    runtime_authorized_connector_types=runtime_authorized_connector_types,
                )
            )
        )

        if connector_types:
            statement = statement.where(Connector.connector_type.in_(list(connector_types)))

        statement = (
            statement.order_by(
                distance.asc(),
                SourceDocument.last_indexed_at.desc(),
                SourceDocument.source_updated_at.desc(),
                DocumentChunk.chunk_index.asc(),
            )
            .limit(max(limit * 20, 40))
        )

        return self.map_candidate_rows(
            cast(Sequence[dict[str, Any]], self.session.execute(statement).mappings().all()),
            rank_field="vector_rank",
        )

    def load_lexical_candidates(
        self,
        *,
        query_terms: Sequence[str],
        principal_ids: Sequence[str],
        connector_types: Sequence[ConnectorType],
        runtime_authorized_connector_types: Sequence[ConnectorType],
        limit: int,
    ) -> list[RetrievedChunkCandidate]:
        statement = (
            select(
                DocumentChunk.id.label("chunk_id"),
                SourceDocument.id.label("document_id"),
                Connector.id.label("connector_id"),
                Connector.connector_type.label("connector_type"),
                SourceDocument.title.label("title"),
                SourceDocument.source_url.label("source_url"),
                DocumentChunk.citation_text.label("citation_text"),
                DocumentChunk.content.label("content"),
                DocumentChunk.allowed_principal_ids.label("allowed_principal_ids"),
                SourceDocument.metadata_json.label("document_metadata"),
                DocumentChunk.metadata_json.label("chunk_metadata"),
                SourceDocument.source_updated_at.label("source_updated_at"),
                DocumentChunk.chunk_index.label("chunk_index"),
            )
            .join(SourceDocument, SourceDocument.id == DocumentChunk.document_id)
            .join(Connector, Connector.id == SourceDocument.connector_id)
            .where(SourceDocument.status == DocumentStatus.ACTIVE)
            .where(
                self.build_principal_prefilter_clause(
                    principal_ids=principal_ids,
                    runtime_authorized_connector_types=runtime_authorized_connector_types,
                )
            )
        )

        if connector_types:
            statement = statement.where(Connector.connector_type.in_(list(connector_types)))

        term_filters = []
        for term in query_terms:
            pattern = f"%{term}%"
            term_filters.extend(
                [
                    DocumentChunk.content.ilike(pattern),
                    DocumentChunk.citation_text.ilike(pattern),
                    SourceDocument.title.ilike(pattern),
                    SourceDocument.metadata_json["path_text"].astext.ilike(pattern),
                ]
            )

        statement = (
            statement.where(or_(*term_filters))
            .order_by(
                SourceDocument.last_indexed_at.desc(),
                SourceDocument.source_updated_at.desc(),
                DocumentChunk.chunk_index.asc(),
            )
            .limit(max(limit * 10, 20))
        )

        return self.map_candidate_rows(
            cast(Sequence[dict[str, Any]], self.session.execute(statement).mappings().all()),
            rank_field="lexical_rank",
        )

    @staticmethod
    def map_candidate_rows(
        rows: Sequence[dict[str, Any]],
        *,
        rank_field: str | None = None,
    ) -> list[RetrievedChunkCandidate]:
        return [
            RetrievedChunkCandidate(
                chunk_id=row["chunk_id"],
                document_id=row["document_id"],
                connector_id=row["connector_id"],
                connector_type=row["connector_type"],
                title=row["title"],
                source_url=row["source_url"],
                citation_text=row["citation_text"],
                content=row["content"],
                allowed_principal_ids=tuple(row["allowed_principal_ids"] or ()),
                document_metadata=dict(row["document_metadata"] or {}),
                chunk_metadata=dict(row["chunk_metadata"] or {}),
                source_updated_at=row["source_updated_at"],
                chunk_index=row["chunk_index"],
                vector_distance=row.get("vector_distance"),
                vector_rank=(index if rank_field == "vector_rank" else None),
                lexical_rank=(index if rank_field == "lexical_rank" else None),
            )
            for index, row in enumerate(rows, start=1)
        ]

    @staticmethod
    def merge_candidates(
        *,
        vector_candidates: Sequence[RetrievedChunkCandidate],
        lexical_candidates: Sequence[RetrievedChunkCandidate],
    ) -> list[RetrievedChunkCandidate]:
        merged_by_chunk_id: dict[UUID, RetrievedChunkCandidate] = {}

        for candidate in vector_candidates:
            merged_by_chunk_id[candidate.chunk_id] = candidate

        for candidate in lexical_candidates:
            existing = merged_by_chunk_id.get(candidate.chunk_id)
            if existing is None:
                merged_by_chunk_id[candidate.chunk_id] = candidate
                continue
            merged_by_chunk_id[candidate.chunk_id] = RetrievedChunkCandidate(
                chunk_id=existing.chunk_id,
                document_id=existing.document_id,
                connector_id=existing.connector_id,
                connector_type=existing.connector_type,
                title=existing.title,
                source_url=existing.source_url,
                citation_text=existing.citation_text,
                content=existing.content,
                allowed_principal_ids=existing.allowed_principal_ids,
                document_metadata=existing.document_metadata,
                chunk_metadata=existing.chunk_metadata,
                source_updated_at=existing.source_updated_at,
                chunk_index=existing.chunk_index,
                vector_distance=existing.vector_distance
                if existing.vector_distance is not None
                else candidate.vector_distance,
                vector_rank=existing.vector_rank if existing.vector_rank is not None else candidate.vector_rank,
                lexical_rank=existing.lexical_rank if existing.lexical_rank is not None else candidate.lexical_rank,
            )

        return list(merged_by_chunk_id.values())

    def authorize_candidates(
        self,
        candidates: Sequence[RetrievedChunkCandidate],
        *,
        principal_ids: Sequence[str],
        actor: CurrentActor | None,
    ) -> tuple[list[RetrievedChunkCandidate], dict[str, object]]:
        if not candidates:
            return [], {
                "reason_counts": {},
                "allowed_count": 0,
                "denied_count": 0,
            }

        authorized: list[RetrievedChunkCandidate] = []
        reason_counts: dict[str, int] = {}
        denied_count = 0
        plugin_registry = get_plugin_registry()

        for candidate in candidates:
            plugin = plugin_registry.get_by_connector_type(candidate.connector_type)
            if supports_retrieval_authorization(plugin):
                authorization = plugin.authorize_retrieval_candidate(
                    service=self.retrieval_service,
                    candidate=candidate,
                    principal_ids=principal_ids,
                    actor=actor,
                )
            else:
                authorization = PluginRetrievalAuthorizationResult(candidate=candidate)
            if authorization.reason_code is not None:
                reason_counts[authorization.reason_code] = reason_counts.get(authorization.reason_code, 0) + 1
            if authorization.candidate is None:
                denied_count += 1
                continue
            authorized.append(cast(RetrievedChunkCandidate, authorization.candidate))
        return authorized, {
            "reason_counts": reason_counts,
            "allowed_count": len(authorized),
            "denied_count": denied_count,
        }

    @staticmethod
    def build_principal_prefilter_clause(
        *,
        principal_ids: Sequence[str],
        runtime_authorized_connector_types: Sequence[ConnectorType],
    ):
        if runtime_authorized_connector_types:
            return or_(
                Connector.connector_type.in_(list(runtime_authorized_connector_types)),
                DocumentChunk.allowed_principal_ids.overlap(list(principal_ids)),
            )
        return DocumentChunk.allowed_principal_ids.overlap(list(principal_ids))

    @staticmethod
    def read_runtime_authorized_connector_types(
        connector_types: Sequence[ConnectorType],
    ) -> tuple[ConnectorType, ...]:
        requested_connector_types = None if not connector_types else set(connector_types)
        runtime_authorized_connector_types: list[ConnectorType] = []
        for plugin in get_plugin_registry().list_plugins():
            connector_type = plugin.metadata.connector_type
            if requested_connector_types is not None and connector_type not in requested_connector_types:
                continue
            if plugin.metadata.retrieval_principal_filter_mode == "plugin_runtime":
                runtime_authorized_connector_types.append(connector_type)
        return tuple(runtime_authorized_connector_types)
