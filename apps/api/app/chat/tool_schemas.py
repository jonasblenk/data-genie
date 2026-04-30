from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from app.auth.service import CurrentActor
from app.chat.providers import ChatCitationRecord, LiveDocumentContext
from data_genie_plugin_base import ConnectorType
from app.retrieval.service import RetrievalSearchHit


def utcnow() -> datetime:
    return datetime.now(tz=UTC)


@dataclass(frozen=True, slots=True)
class ToolExecutionResult:
    citations: tuple[RetrievalSearchHit, ...] = ()
    live_context: LiveDocumentContext | None = None
    live_contexts: tuple[LiveDocumentContext, ...] = ()
    document_id: UUID | None = None
    title: str | None = None
    source_url: str | None = None
    result_summary: str | None = None
    approval_id: str | None = None
    approval_status: str | None = None
    search_results: tuple[dict[str, object], ...] = ()
    display_payload: dict[str, object] | None = None
    debug_payload: dict[str, object] | None = None


class ChatTool(Protocol):
    name: str
    connector_type: ConnectorType

    def execute(
        self,
        *,
        actor: CurrentActor,
        request_id: str,
        query: str,
        arguments: dict[str, object],
    ) -> ToolExecutionResult:
        ...


@dataclass(slots=True)
class ToolCallRecord:
    id: str
    phase: str
    tool_name: str
    connector_type: str
    status: str
    tool_kind: str | None = None
    plugin_id: str | None = None
    plugin_label: str | None = None
    llm_initiated: bool = False
    arguments: dict[str, object] = field(default_factory=dict)
    result: dict[str, object] | None = None
    result_summary: str | None = None
    approval_id: str | None = None
    approval_status: str | None = None
    search_results: tuple[dict[str, object], ...] = ()
    document_id: str | None = None
    title: str | None = None
    source_url: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "phase": self.phase,
            "tool_name": self.tool_name,
            "connector_type": self.connector_type,
            "tool_kind": self.tool_kind,
            "plugin_id": self.plugin_id,
            "plugin_label": self.plugin_label,
            "status": self.status,
            "llm_initiated": self.llm_initiated,
            "arguments": dict(self.arguments),
            "result": None if self.result is None else dict(self.result),
            "result_summary": self.result_summary,
            "approval_id": self.approval_id,
            "approval_status": self.approval_status,
            "search_results": list(self.search_results),
            "document_id": self.document_id,
            "title": self.title,
            "source_url": self.source_url,
            "started_at": None if self.started_at is None else self.started_at.isoformat(),
            "completed_at": None if self.completed_at is None else self.completed_at.isoformat(),
            "error": self.error,
        }


@dataclass(frozen=True, slots=True)
class ChatOrchestrationResult:
    message: str
    answer: str
    answer_mode: str
    citations: tuple[ChatCitationRecord, ...]
    tool_calls: tuple[dict[str, object], ...]
    generation_provider: str | None = None
    generation_model: str | None = None
    generation_usage: dict[str, int] | None = None
    generation_error: str | None = None
    response_duration_seconds: float | None = None
    llm_debug: dict[str, object] | None = None


@dataclass(frozen=True, slots=True)
class SystemPromptContext:
    connector_types: tuple[ConnectorType, ...]
    message: str
    conversation_history: Sequence[object]
    seed_citations: Sequence[RetrievalSearchHit]
    followup_citations: Sequence[RetrievalSearchHit]
    live_contexts: Sequence[LiveDocumentContext]
