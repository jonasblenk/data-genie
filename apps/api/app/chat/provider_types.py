from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from app.retrieval.service import RetrievalSearchHit


@dataclass(frozen=True, slots=True)
class ChatGenerationResult:
    answer: str
    provider: str
    model: str
    usage: dict[str, int] | None = None
    debug_payload: dict[str, object] | None = None
    citations: tuple["ChatCitationRecord", ...] = ()


@dataclass(frozen=True, slots=True)
class ChatConversationTurn:
    role: str
    content: str


@dataclass(frozen=True, slots=True)
class ResolvedChatConfiguration:
    provider: str
    model: str | None
    api_key: str | None
    base_url: str
    temperature: float
    timeout_seconds: float
    openrouter_provider_slug: str | None = None


@dataclass(frozen=True, slots=True)
class HttpResponse:
    status_code: int
    body: bytes


@dataclass(frozen=True, slots=True)
class LiveDocumentContext:
    tool_name: str
    connector_type: str
    title: str
    source_url: str | None
    content: str
    citation_indices: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class ChatCitationRecord:
    kind: str
    title: str
    source_url: str | None
    snippet: str
    document_id: str | None = None
    chunk_id: str | None = None
    connector_type: str = "web"
    plugin_id: str | None = None
    plugin_label: str | None = None
    citation_text: str | None = None
    path: str | None = None
    score: int | None = None

    @classmethod
    def from_retrieval_hit(cls, hit: RetrievalSearchHit) -> "ChatCitationRecord":
        from data_genie_plugin_base.api_runtime import get_plugin_registry

        plugin_id = None
        plugin_label = None
        try:
            plugin_metadata = get_plugin_registry().get_by_connector_type(hit.connector_type).metadata
            plugin_id = plugin_metadata.plugin_id
            plugin_label = plugin_metadata.label
        except KeyError:
            plugin_id = None
            plugin_label = None
        return cls(
            kind="retrieval",
            document_id=str(hit.document_id),
            chunk_id=str(hit.chunk_id),
            connector_type=hit.connector_type,
            plugin_id=plugin_id,
            plugin_label=plugin_label,
            title=hit.title,
            source_url=hit.source_url,
            citation_text=hit.citation_text,
            path=hit.path,
            snippet=hit.snippet,
            score=hit.score,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "document_id": self.document_id,
            "chunk_id": self.chunk_id,
            "connector_type": self.connector_type,
            "plugin_id": self.plugin_id,
            "plugin_label": self.plugin_label,
            "title": self.title,
            "source_url": self.source_url,
            "citation_text": self.citation_text,
            "path": self.path,
            "snippet": self.snippet,
            "score": self.score,
        }


@dataclass(frozen=True, slots=True)
class ProviderToolCall:
    name: str
    arguments: dict[str, object]
    debug_payload: dict[str, object] | None = None


@dataclass(frozen=True, slots=True)
class ProviderToolDefinition:
    name: str
    description: str
    parameters: dict[str, object]


@dataclass(frozen=True, slots=True)
class ProviderToolInvocation:
    id: str
    name: str
    arguments: dict[str, object]
    debug_payload: dict[str, object] | None = None


@dataclass(frozen=True, slots=True)
class ProviderTranscriptMessage:
    role: str
    content: str | None = None
    tool_calls: tuple[ProviderToolInvocation, ...] = ()
    tool_call_id: str | None = None


@dataclass(frozen=True, slots=True)
class ProviderToolRoundResult:
    content: str | None
    tool_calls: tuple[ProviderToolInvocation, ...]
    provider: str
    model: str
    usage: dict[str, int] | None = None
    debug_payload: dict[str, object] | None = None


class ProviderToolSelectionError(RuntimeError):
    def __init__(self, message: str, *, debug_payload: dict[str, object] | None = None) -> None:
        super().__init__(message)
        self.debug_payload = debug_payload


class HttpTransport(Protocol):
    def request(
        self,
        *,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        timeout_seconds: float,
    ) -> HttpResponse:
        ...


class ChatProvider(Protocol):
    def is_enabled(self) -> bool:
        ...

    def supports_web_search(self) -> bool:
        ...

    def generate_general_answer(
        self,
        *,
        message: str,
        conversation_history: Sequence[ChatConversationTurn] = (),
    ) -> ChatGenerationResult:
        ...

    def generate_general_answer_with_web_search(
        self,
        *,
        message: str,
        conversation_history: Sequence[ChatConversationTurn] = (),
    ) -> ChatGenerationResult:
        ...

    def generate_answer(
        self,
        *,
        message: str,
        citations: list[RetrievalSearchHit],
        conversation_history: Sequence[ChatConversationTurn] = (),
        live_contexts: Sequence[LiveDocumentContext] = (),
        search_languages: Sequence[str] = (),
    ) -> ChatGenerationResult:
        ...

    def generate_grounded_answer_from_context(
        self,
        *,
        message: str,
        system_prompt: str,
        conversation_history: Sequence[ChatConversationTurn] = (),
        seed_citations: Sequence[RetrievalSearchHit] = (),
        followup_citations: Sequence[RetrievalSearchHit] = (),
        live_contexts: Sequence[LiveDocumentContext] = (),
        search_languages: Sequence[str] = (),
    ) -> ChatGenerationResult:
        ...

    def select_write_action(
        self,
        *,
        message: str,
        connector_label: str,
        tools: Sequence[ProviderToolDefinition],
        conversation_history: Sequence[ChatConversationTurn] = (),
    ) -> ProviderToolCall | None:
        ...

    def run_grounded_tool_round(
        self,
        *,
        system_prompt: str,
        transcript: Sequence[ProviderTranscriptMessage],
        tools: Sequence[ProviderToolDefinition],
    ) -> ProviderToolRoundResult:
        ...
