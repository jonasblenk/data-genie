from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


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
class ProviderTranscriptMessage:
    role: str
    content: str | None = None


class HttpTransport(Protocol):
    def request(
        self,
        *,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        timeout_seconds: float,
    ) -> HttpResponse: ...


class ChatProvider(Protocol):
    def is_enabled(self) -> bool: ...

    def supports_web_search(self) -> bool: ...

    def generate_general_answer(
        self,
        *,
        message: str,
        conversation_history: Sequence[ChatConversationTurn] = (),
    ) -> ChatGenerationResult: ...

    def generate_general_answer_with_web_search(
        self,
        *,
        message: str,
        conversation_history: Sequence[ChatConversationTurn] = (),
    ) -> ChatGenerationResult: ...
