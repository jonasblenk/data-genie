from dataclasses import dataclass
from app.chat.provider_types import ChatCitationRecord


@dataclass(frozen=True, slots=True)
class ChatOrchestrationResult:
    message: str
    answer: str
    answer_mode: str
    citations: tuple[ChatCitationRecord, ...] = ()
    tool_calls: tuple[dict[str, object], ...] = ()
    generation_provider: str | None = None
    generation_model: str | None = None
    generation_usage: dict[str, int] | None = None
    generation_error: str | None = None
    response_duration_seconds: float | None = None
    llm_debug: dict[str, object] | None = None
