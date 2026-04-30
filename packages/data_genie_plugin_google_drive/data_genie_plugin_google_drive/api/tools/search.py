from __future__ import annotations

from dataclasses import dataclass

from data_genie_plugin_base import CurrentActor
from app.chat.tool_schemas import ToolExecutionResult
from data_genie_plugin_base import ConnectorType
from app.retrieval.service import RetrievalService


@dataclass(slots=True)
class GoogleDriveSearchTool:
    retrieval_service: RetrievalService
    name: str = "google_drive_search_documents"
    connector_type: ConnectorType = "google_drive"

    def execute(
        self,
        *,
        actor: CurrentActor,
        request_id: str,
        query: str,
        arguments: dict[str, object],
    ) -> ToolExecutionResult:
        limit = arguments.get("limit", 5)
        resolved_limit = limit if isinstance(limit, int) and limit > 0 else 5
        lexical_enabled = arguments.get("lexical_enabled", True)
        hits, retrieval_debug = self.retrieval_service.retrieve_hits_with_debug(
            query=query,
            principal_ids=actor.principal_ids,
            limit=resolved_limit,
            connector_types=[self.connector_type],
            lexical_enabled=bool(lexical_enabled),
        )
        return ToolExecutionResult(
            citations=tuple(hits),
            result_summary=f"Found {len(hits)} authorized Google Drive search results.",
            search_results=tuple(
                {
                    "document_id": str(hit.document_id),
                    "title": hit.title,
                    "score": hit.score,
                }
                for hit in hits
            ),
            debug_payload={
                "request": {
                    "query": query,
                    "connector_types": [self.connector_type],
                    "lexical_enabled": bool(lexical_enabled),
                    "limit": resolved_limit,
                },
                "top_hits": [
                    {
                        "document_id": str(hit.document_id),
                        "title": hit.title,
                        "score": hit.score,
                    }
                    for hit in hits[:10]
                ],
                "retrieval_runs": [{"query": query, "debug": retrieval_debug}],
            },
        )
