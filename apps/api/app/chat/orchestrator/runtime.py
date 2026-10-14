from collections.abc import Generator, Sequence
from dataclasses import dataclass
from time import monotonic
from uuid import UUID
from app.auth.service import CurrentActor
from app.chat.helpers import build_general_fallback_answer
from app.chat.providers import ChatProvider, ChatConversationTurn
from app.chat.streaming import chunk_text_for_stream
from app.chat.results import ChatOrchestrationResult


@dataclass(slots=True)
class ChatOrchestrator:
    provider: ChatProvider

    def run_stream(
        self,
        *,
        message: str,
        web_search_enabled: bool = False,
        actor: CurrentActor,
        request_id: str,
        session_id: UUID | None = None,
        conversation_history: Sequence[ChatConversationTurn] = (),
    ) -> Generator[tuple[str, dict[str, object]], None, ChatOrchestrationResult]:
        started_at = monotonic()
        yield (
            "run.started",
            {
                "run_id": request_id,
                "session_id": None if session_id is None else str(session_id),
                "chat_mode": "general",
                "web_search_enabled": web_search_enabled,
            },
        )
        result = self._run_general(
            message=message.strip(),
            conversation_history=conversation_history,
            web_search_enabled=web_search_enabled,
            started_at=started_at,
        )
        for chunk in chunk_text_for_stream(result.answer):
            yield (
                "answer.chunk",
                {
                    "run_id": request_id,
                    "session_id": None if session_id is None else str(session_id),
                    "content": chunk,
                },
            )
        yield (
            "answer.completed",
            self._build_answer_completed_payload(
                run_id=request_id, session_id=session_id, result=result
            ),
        )
        return result

    def _run_general(
        self,
        *,
        message: str,
        conversation_history: Sequence[ChatConversationTurn],
        web_search_enabled: bool,
        started_at: float,
    ) -> ChatOrchestrationResult:
        if not self.provider.is_enabled():
            return ChatOrchestrationResult(
                message=message,
                answer=build_general_fallback_answer(message=message),
                answer_mode="general_unavailable",
                citations=(),
                tool_calls=(),
                response_duration_seconds=round(monotonic() - started_at, 3),
            )
        generation = (
            self.provider.generate_general_answer_with_web_search(
                message=message,
                conversation_history=conversation_history,
            )
            if web_search_enabled and self.provider.supports_web_search()
            else self.provider.generate_general_answer(
                message=message,
                conversation_history=conversation_history,
            )
        )
        return ChatOrchestrationResult(
            message=message,
            answer=generation.answer,
            answer_mode="provider_general_web"
            if web_search_enabled and self.provider.supports_web_search()
            else "provider_general",
            citations=tuple(generation.citations),
            tool_calls=(),
            generation_provider=generation.provider,
            generation_model=generation.model,
            generation_usage=generation.usage,
            generation_error=None,
            response_duration_seconds=round(monotonic() - started_at, 3),
            llm_debug=generation.debug_payload,
        )

    @staticmethod
    def _build_answer_completed_payload(
        *,
        run_id: str,
        session_id: UUID | None,
        result: ChatOrchestrationResult,
    ) -> dict[str, object]:
        return {
            "run_id": run_id,
            "session_id": None if session_id is None else str(session_id),
            "message": result.message,
            "answer": result.answer,
            "answer_mode": result.answer_mode,
            "generation_provider": result.generation_provider,
            "generation_model": result.generation_model,
            "generation_usage": result.generation_usage,
            "generation_error": result.generation_error,
            "response_duration_seconds": result.response_duration_seconds,
            "llm_debug": result.llm_debug,
            "citations": [citation.to_dict() for citation in result.citations],
            "tool_calls": list(result.tool_calls),
        }
