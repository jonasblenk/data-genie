from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from time import monotonic

from sqlalchemy.orm import Session

from app.auth.service import CurrentActor, ensure_actor_persisted
from data_genie_plugin_base import ConnectorType
from app.db.models import (
    AuditActorType,
    AuditEvent,
    AuditSeverity,
)
from app.embeddings import (
    DisabledEmbeddingProvider,
    EMBEDDING_VECTOR_DIMENSIONS,
    EmbeddingProvider,
    ResolvedEmbeddingProviderConfiguration,
    build_embedding_provider_from_configuration,
)
from app.retrieval.candidate_loader import RetrievalCandidateLoader
from app.retrieval.ranking import (
    duration_ms,
    search_retrieval_candidates,
    search_retrieval_candidates_with_debug,
)
from app.retrieval.types import RetrievedChunkCandidate, RetrievalSearchHit

@dataclass(slots=True)
class RetrievalService:
    session: Session
    embedding_provider: EmbeddingProvider | None = None

    def __post_init__(self) -> None:
        if self.embedding_provider is None:
            try:
                from app.admin_settings.service import AdminSettingsService

                resolved = AdminSettingsService(self.session).resolve_embedding_runtime_configuration()
                self.embedding_provider = build_embedding_provider_from_configuration(
                    ResolvedEmbeddingProviderConfiguration(
                        provider_id=resolved.provider_id,
                        model_id=resolved.model_id,
                        api_key=resolved.api_key,
                        base_url=resolved.base_url,
                        dimensions=EMBEDDING_VECTOR_DIMENSIONS,
                        timeout_seconds=resolved.timeout_seconds,
                    )
                )
            except RuntimeError:
                self.embedding_provider = DisabledEmbeddingProvider()

    def retrieve_hits(
        self,
        *,
        query: str,
        principal_ids: Sequence[str],
        limit: int,
        connector_types: Sequence[ConnectorType],
        actor: CurrentActor | None = None,
        lexical_enabled: bool = True,
    ) -> list[RetrievalSearchHit]:
        hits, _debug = self.retrieve_hits_with_debug(
            query=query,
            principal_ids=principal_ids,
            limit=limit,
            connector_types=connector_types,
            actor=actor,
            lexical_enabled=lexical_enabled,
        )
        return hits

    def retrieve_hits_with_debug(
        self,
        *,
        query: str,
        principal_ids: Sequence[str],
        limit: int,
        connector_types: Sequence[ConnectorType],
        actor: CurrentActor | None = None,
        lexical_enabled: bool = True,
    ) -> tuple[list[RetrievalSearchHit], dict[str, object]]:
        normalized_query = query.strip()
        retrieval_started_at = monotonic()
        embedding_started_at = monotonic()
        embedding_provider = self.embedding_provider
        if embedding_provider is None:
            raise RuntimeError("Embedding provider is unavailable.")
        query_embedding = embedding_provider.embed_query(normalized_query)
        embedding_ms = duration_ms(embedding_started_at)
        candidates, candidate_debug = self._load_candidates_with_debug(
            query=normalized_query,
            query_embedding=query_embedding,
            principal_ids=principal_ids,
            connector_types=connector_types,
            limit=limit,
            actor=actor,
            lexical_enabled=lexical_enabled,
        )
        merge_rank_started_at = monotonic()
        hits, ranking_debug = search_retrieval_candidates_with_debug(
            candidates,
            query=normalized_query,
            principal_ids=principal_ids,
            limit=limit,
            connector_types=connector_types,
        )
        merge_rank_ms = duration_ms(merge_rank_started_at)
        debug_payload = {
            "timings_ms": {
                "embedding": embedding_ms,
                "vector_query": candidate_debug["vector_query_ms"],
                "lexical_query": candidate_debug["lexical_query_ms"],
                "merge_rank": merge_rank_ms,
                "rerank": ranking_debug["rerank_ms"],
                "total": duration_ms(retrieval_started_at),
            },
            "candidate_counts": {
                "vector": candidate_debug["vector_candidate_count"],
                "lexical": candidate_debug["lexical_candidate_count"],
                "merged": len(candidates),
                "reranked": ranking_debug["reranked_candidate_count"],
                "rerank_promoted": ranking_debug["rerank_promoted_count"],
                "hits": len(hits),
            },
            "acl": candidate_debug["acl_debug"],
        }
        return hits, debug_payload

    def search(
        self,
        *,
        query: str,
        principal_ids: Sequence[str],
        limit: int,
        connector_types: Sequence[ConnectorType],
        actor: CurrentActor,
        request_id: str,
        lexical_enabled: bool = True,
    ) -> list[dict[str, object]]:
        normalized_query = query.strip()
        persisted_actor = ensure_actor_persisted(self.session, actor)
        results, retrieval_debug = self.retrieve_hits_with_debug(
            query=normalized_query,
            principal_ids=persisted_actor.principal_ids,
            limit=limit,
            connector_types=connector_types,
            actor=persisted_actor,
            lexical_enabled=lexical_enabled,
        )

        self.session.add(
            AuditEvent(
                event_name="retrieval.query_executed",
                actor_type=AuditActorType.USER,
                actor_id=persisted_actor.email,
                severity=AuditSeverity.INFO,
                request_id=request_id,
                target_type="retrieval.query",
                target_id=request_id,
                metadata_json={
                    "query": normalized_query,
                    "connector_types": [connector_type for connector_type in connector_types],
                    "lexical_enabled": lexical_enabled,
                    "principal_count": len(persisted_actor.principal_ids),
                    "result_count": len(results),
                    "acl": retrieval_debug.get("acl"),
                    "citations": [
                        {
                            "document_id": str(result.document_id),
                            "chunk_id": str(result.chunk_id),
                        }
                        for result in results
                    ],
                },
            )
        )
        self.session.commit()

        return [
            {
                "score": result.score,
                "snippet": result.snippet,
                "citation": {
                    "document_id": result.document_id,
                    "chunk_id": result.chunk_id,
                    "connector_type": result.connector_type,
                    "title": result.title,
                    "source_url": result.source_url,
                    "citation_text": result.citation_text,
                    "path": result.path,
                },
            }
            for result in results
        ]

    def _load_candidates(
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
        return RetrievalCandidateLoader(session=self.session, retrieval_service=self).load_candidates(
            query=query,
            query_embedding=query_embedding,
            principal_ids=principal_ids,
            connector_types=connector_types,
            limit=limit,
            actor=actor,
            lexical_enabled=lexical_enabled,
        )

    def _load_candidates_with_debug(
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
        return RetrievalCandidateLoader(session=self.session, retrieval_service=self).load_candidates_with_debug(
            query=query,
            query_embedding=query_embedding,
            principal_ids=principal_ids,
            connector_types=connector_types,
            limit=limit,
            actor=actor,
            lexical_enabled=lexical_enabled,
        )

    def _load_vector_candidates(
        self,
        *,
        query_embedding: Sequence[float],
        principal_ids: Sequence[str],
        connector_types: Sequence[ConnectorType],
        runtime_authorized_connector_types: Sequence[ConnectorType],
        limit: int,
    ) -> list[RetrievedChunkCandidate]:
        return RetrievalCandidateLoader(session=self.session, retrieval_service=self).load_vector_candidates(
            query_embedding=query_embedding,
            principal_ids=principal_ids,
            connector_types=connector_types,
            runtime_authorized_connector_types=runtime_authorized_connector_types,
            limit=limit,
        )

    def _load_lexical_candidates(
        self,
        *,
        query_terms: Sequence[str],
        principal_ids: Sequence[str],
        connector_types: Sequence[ConnectorType],
        runtime_authorized_connector_types: Sequence[ConnectorType],
        limit: int,
    ) -> list[RetrievedChunkCandidate]:
        return RetrievalCandidateLoader(session=self.session, retrieval_service=self).load_lexical_candidates(
            query_terms=query_terms,
            principal_ids=principal_ids,
            connector_types=connector_types,
            runtime_authorized_connector_types=runtime_authorized_connector_types,
            limit=limit,
        )

    def _authorize_candidates(
        self,
        candidates: Sequence[RetrievedChunkCandidate],
        *,
        principal_ids: Sequence[str],
        actor: CurrentActor | None,
    ) -> tuple[list[RetrievedChunkCandidate], dict[str, object]]:
        return RetrievalCandidateLoader(session=self.session, retrieval_service=self).authorize_candidates(
            candidates,
            principal_ids=principal_ids,
            actor=actor,
        )

    @staticmethod
    def _merge_candidates(
        *,
        vector_candidates: Sequence[RetrievedChunkCandidate],
        lexical_candidates: Sequence[RetrievedChunkCandidate],
    ) -> list[RetrievedChunkCandidate]:
        return RetrievalCandidateLoader.merge_candidates(
            vector_candidates=vector_candidates,
            lexical_candidates=lexical_candidates,
        )


def get_retrieval_service(session: Session) -> RetrievalService:
    return RetrievalService(session=session)
