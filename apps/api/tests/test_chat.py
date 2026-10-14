from __future__ import annotations

# pyright: reportArgumentType=false, reportAttributeAccessIssue=false
import json
from datetime import datetime, UTC
from uuid import UUID, uuid4
from unittest.mock import Mock
import pytest
from app.chat.providers import (
    AnthropicChatProvider,
    OpenAIChatProvider,
    ChatConversationTurn,
    ChatGenerationResult,
    ChatCitationRecord,
    ResolvedChatConfiguration,
    UrlLibHttpTransport,
    HttpResponse,
    build_default_chat_provider,
    build_chat_provider_from_configuration,
    build_general_generation_prompts,
)
from app.chat.service import ChatService
from app.chat.helpers import (
    build_general_fallback_answer,
    build_conversation_history_turns,
    derive_latest_user_message_from_messages,
    sort_chat_messages_for_display,
)
from app.db.models import ChatMessage, ChatSession, ChatRole
from app.config import Settings


class FakeTransport(UrlLibHttpTransport):
    def __init__(self, response_body: bytes, *, status_code: int = 200) -> None:
        self.response_body = response_body
        self.status_code = status_code
        self.calls: list[dict[str, object]] = []

    def request(
        self,
        *,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        timeout_seconds: float,
    ):
        self.calls.append(
            {
                "method": method,
                "url": url,
                "headers": headers,
                "body": body.decode("utf-8") if body else None,
                "timeout_seconds": timeout_seconds,
            }
        )
        return HttpResponse(status_code=self.status_code, body=self.response_body)


def test_build_general_generation_prompts_do_not_require_sources() -> None:
    developer_prompt, user_prompt = build_general_generation_prompts(
        message="What is a rollout checklist?"
    )

    assert "internal enterprise" not in developer_prompt
    assert "indexed company" not in developer_prompt
    assert user_prompt == "Question: What is a rollout checklist?"


def test_build_general_generation_prompts_include_recent_conversation() -> None:
    _developer_prompt, user_prompt = build_general_generation_prompts(
        message="How should we stage it?",
        conversation_history=[
            ChatConversationTurn(role="user", content="We need a rollout checklist."),
            ChatConversationTurn(
                role="assistant", content="Start with owner, risk, and rollback sections."
            ),
        ],
    )

    assert "Recent conversation:" in user_prompt
    assert "User: We need a rollout checklist." in user_prompt
    assert "Assistant: Start with owner, risk, and rollback sections." in user_prompt
    assert "Question: How should we stage it?" in user_prompt


def test_openai_chat_provider_supports_general_answers() -> None:
    transport = FakeTransport(
        b'{"choices":[{"message":{"content":"A rollout checklist is a release readiness list."}}],"usage":{"prompt_tokens":8,"completion_tokens":6,"total_tokens":14}}'
    )
    provider = OpenAIChatProvider(
        api_key="test-key",
        base_url="https://api.openai.com/v1",
        model="gpt-test",
        temperature=0.2,
        timeout_seconds=12.0,
        transport=transport,
    )

    result = provider.generate_general_answer(message="What is a rollout checklist?")

    assert result.answer == "A rollout checklist is a release readiness list."
    assert result.provider == "openai"
    assert result.model == "gpt-test"
    assert result.usage == {"prompt_tokens": 8, "completion_tokens": 6, "total_tokens": 14}
    assert "What is a rollout checklist?" in str(transport.calls[0]["body"])


def test_openai_chat_provider_sends_general_history_as_native_transcript_messages() -> None:
    transport = FakeTransport(
        b'{"choices":[{"message":{"content":"Stage rollout by risk tier."}}],"usage":{"prompt_tokens":9,"completion_tokens":5,"total_tokens":14}}'
    )
    provider = OpenAIChatProvider(
        api_key="test-key",
        base_url="https://api.openai.com/v1",
        model="gpt-test",
        temperature=0.2,
        timeout_seconds=12.0,
        transport=transport,
    )

    provider.generate_general_answer(
        message="How should we stage it?",
        conversation_history=(
            ChatConversationTurn(role="user", content="We need a rollout checklist."),
            ChatConversationTurn(
                role="assistant", content="Start with owner, risk, and rollback sections."
            ),
        ),
    )

    payload = json.loads(str(transport.calls[0]["body"]))
    assert payload["messages"][0]["role"] == "developer"
    assert payload["messages"][1] == {"role": "user", "content": "We need a rollout checklist."}
    assert payload["messages"][2] == {
        "role": "assistant",
        "content": "Start with owner, risk, and rollback sections.",
    }
    assert payload["messages"][3] == {
        "role": "user",
        "content": "Question: How should we stage it?",
    }


def test_openai_chat_provider_supports_web_grounded_general_answers() -> None:
    transport = FakeTransport(
        b'{"output_text":"A rollout checklist tracks readiness and release risks.","output":[{"type":"message","content":[{"type":"output_text","text":"A rollout checklist tracks readiness and release risks.","annotations":[{"type":"url_citation","url":"https://example.com/rollout-checklist","title":"Rollout checklist guide","quote":"A rollout checklist tracks readiness and release risks."}]}]}],"usage":{"input_tokens":11,"output_tokens":8}}'
    )
    provider = OpenAIChatProvider(
        api_key="test-key",
        base_url="https://api.openai.com/v1",
        model="gpt-test",
        temperature=0.2,
        timeout_seconds=12.0,
        transport=transport,
    )

    result = provider.generate_general_answer_with_web_search(
        message="What is a rollout checklist?"
    )

    assert result.answer == "A rollout checklist tracks readiness and release risks."
    assert result.provider == "openai"
    assert result.model == "gpt-test"
    assert result.usage == {"prompt_tokens": 11, "completion_tokens": 8, "total_tokens": 19}
    assert len(result.citations) == 1
    assert result.citations[0].kind == "web"
    assert result.citations[0].source_url == "https://example.com/rollout-checklist"
    assert transport.calls[0]["url"] == "https://api.openai.com/v1/responses"
    assert '"tools": [{"type": "web_search"}]' in str(transport.calls[0]["body"])


def test_anthropic_chat_provider_sends_web_search_history_as_native_transcript_messages() -> None:
    transport = FakeTransport(
        b'{"content":[{"type":"text","text":"A rollout checklist tracks readiness and release risks.","citations":[{"type":"web_search_result_location","url":"https://example.com/release-playbook","title":"Release playbook","cited_text":"A rollout checklist tracks readiness and release risks."}]}],"usage":{"input_tokens":10,"output_tokens":7}}'
    )
    provider = AnthropicChatProvider(
        api_key="anthropic-key",
        base_url="https://api.anthropic.com/v1",
        model="claude-sonnet-test",
        temperature=0.1,
        timeout_seconds=12.0,
        transport=transport,
    )

    provider.generate_general_answer_with_web_search(
        message="How should we stage it?",
        conversation_history=(
            ChatConversationTurn(role="user", content="We need a rollout checklist."),
            ChatConversationTurn(
                role="assistant", content="Start with owner, risk, and rollback sections."
            ),
        ),
    )

    payload = json.loads(str(transport.calls[0]["body"]))
    assert payload["messages"][0] == {"role": "user", "content": "We need a rollout checklist."}
    assert payload["messages"][1] == {
        "role": "assistant",
        "content": "Start with owner, risk, and rollback sections.",
    }
    assert payload["messages"][2] == {
        "role": "user",
        "content": "Question: How should we stage it?",
    }


def test_anthropic_chat_provider_supports_general_answers() -> None:
    transport = FakeTransport(
        b'{"content":[{"type":"text","text":"A rollout checklist is a release readiness list."}],"usage":{"input_tokens":9,"output_tokens":6}}'
    )
    provider = AnthropicChatProvider(
        api_key="anthropic-key",
        base_url="https://api.anthropic.com/v1",
        model="claude-sonnet-test",
        temperature=0.1,
        timeout_seconds=12.0,
        transport=transport,
    )

    result = provider.generate_general_answer(message="What is a rollout checklist?")

    assert result.answer == "A rollout checklist is a release readiness list."
    assert result.provider == "anthropic"
    assert result.model == "claude-sonnet-test"
    assert result.usage == {"prompt_tokens": 9, "completion_tokens": 6, "total_tokens": 15}


def test_anthropic_chat_provider_supports_web_grounded_general_answers() -> None:
    transport = FakeTransport(
        b'{"content":[{"type":"text","text":"A rollout checklist tracks readiness and release risks.","citations":[{"type":"web_search_result_location","url":"https://example.com/release-playbook","title":"Release playbook","cited_text":"A rollout checklist tracks readiness and release risks."}]}],"usage":{"input_tokens":10,"output_tokens":7}}'
    )
    provider = AnthropicChatProvider(
        api_key="anthropic-key",
        base_url="https://api.anthropic.com/v1",
        model="claude-sonnet-test",
        temperature=0.1,
        timeout_seconds=12.0,
        transport=transport,
    )

    result = provider.generate_general_answer_with_web_search(
        message="What is a rollout checklist?"
    )

    assert result.answer == "A rollout checklist tracks readiness and release risks."
    assert result.provider == "anthropic"
    assert result.model == "claude-sonnet-test"
    assert result.usage == {"prompt_tokens": 10, "completion_tokens": 7, "total_tokens": 17}
    assert len(result.citations) == 1
    assert result.citations[0].kind == "web"
    assert result.citations[0].source_url == "https://example.com/release-playbook"
    assert '"web_search_20250305"' in str(transport.calls[0]["body"])


def test_build_default_chat_provider_returns_disabled_without_configuration() -> None:
    provider = build_default_chat_provider()

    assert provider.is_enabled() is False


def test_build_chat_provider_from_configuration_supports_openai() -> None:
    provider = build_chat_provider_from_configuration(
        ResolvedChatConfiguration(
            provider="openai",
            model="gpt-5-mini",
            api_key="sk-proj-secret",
            base_url="https://api.openai.com/v1",
            temperature=0.2,
            timeout_seconds=30.0,
        )
    )

    assert provider.is_enabled() is True


def test_build_chat_provider_from_configuration_supports_anthropic() -> None:
    provider = build_chat_provider_from_configuration(
        ResolvedChatConfiguration(
            provider="anthropic",
            model="claude-3-7-sonnet-latest",
            api_key="anthropic-key",
            base_url="https://api.anthropic.com/v1",
            temperature=0.2,
            timeout_seconds=30.0,
        )
    )

    assert provider.is_enabled() is True


def test_build_chat_provider_from_configuration_supports_openrouter() -> None:
    provider = build_chat_provider_from_configuration(
        ResolvedChatConfiguration(
            provider="openrouter",
            model="openai/gpt-5-mini",
            api_key="or-key",
            base_url="https://openrouter.ai/api/v1",
            temperature=0.2,
            timeout_seconds=30.0,
            openrouter_provider_slug="openai",
        )
    )

    assert provider.is_enabled() is True


def test_openrouter_chat_provider_reports_openrouter_provider() -> None:
    transport = FakeTransport(
        b'{"choices":[{"message":{"content":"OpenRouter returned a response."}}],"usage":{"prompt_tokens":8,"completion_tokens":4,"total_tokens":12}}'
    )
    provider = OpenAIChatProvider(
        api_key="or-key",
        base_url="https://openrouter.ai/api/v1",
        model="openai/gpt-5-mini",
        temperature=0.2,
        timeout_seconds=12.0,
        transport=transport,
        provider_name="openrouter",
        openrouter_provider_slug="openai",
    )

    result = provider.generate_general_answer(message="What changed?")

    assert result.provider == "openrouter"
    assert transport.calls[0]["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert '"provider": {"order": ["openai"], "allow_fallbacks": false}' in str(
        transport.calls[0]["body"]
    )


def test_derive_latest_user_message_from_messages_returns_latest_user_message() -> None:
    messages = [
        ChatMessage(
            id=uuid4(),
            session_id=uuid4(),
            role=ChatRole.USER,
            content="Earlier question",
            citations_json=[],
            tool_calls_json=[],
            created_at=datetime(2026, 3, 20, 10, 1, tzinfo=UTC),
        ),
        ChatMessage(
            id=uuid4(),
            session_id=uuid4(),
            role=ChatRole.ASSISTANT,
            content="Intermediate answer",
            citations_json=[],
            tool_calls_json=[],
            created_at=datetime(2026, 3, 20, 10, 2, tzinfo=UTC),
        ),
        ChatMessage(
            id=uuid4(),
            session_id=uuid4(),
            role=ChatRole.USER,
            content="Latest question",
            citations_json=[],
            tool_calls_json=[],
            created_at=datetime(2026, 3, 20, 10, 3, tzinfo=UTC),
        ),
    ]

    assert derive_latest_user_message_from_messages(messages) == "Latest question"


def test_sort_chat_messages_for_display_keeps_user_before_assistant_when_timestamps_tie() -> None:
    session_id = uuid4()
    shared_created_at = datetime(2026, 3, 20, 10, 3, tzinfo=UTC)
    messages = [
        ChatMessage(
            id=uuid4(),
            session_id=session_id,
            role=ChatRole.ASSISTANT,
            content="Answer first from unstable DB ordering",
            citations_json=[],
            tool_calls_json=[],
            created_at=shared_created_at,
        ),
        ChatMessage(
            id=uuid4(),
            session_id=session_id,
            role=ChatRole.USER,
            content="Question should render first",
            citations_json=[],
            tool_calls_json=[],
            created_at=shared_created_at,
        ),
    ]

    ordered = sort_chat_messages_for_display(messages)

    assert [message.role for message in ordered] == [ChatRole.USER, ChatRole.ASSISTANT]


def test_chat_service_session_cursor_round_trip() -> None:
    service = ChatService(session=Mock(), provider=Mock())
    session_model = ChatSession(
        id=uuid4(),
        user_id=uuid4(),
        pseudo_id="0A",
        title=None,
        chat_mode="grounded",
        connector_types_json=["jira"],
        provider="preview",
        model="preview",
        created_at=datetime(2026, 3, 20, 10, 0, tzinfo=UTC),
        updated_at=datetime(2026, 3, 20, 10, 5, tzinfo=UTC),
    )

    cursor = service._encode_session_cursor(session_model)

    assert service._decode_session_cursor(cursor) == (
        session_model.updated_at,
        session_model.created_at,
        session_model.id,
    )


def test_chat_service_rejects_invalid_session_cursor() -> None:
    service = ChatService(session=Mock(), provider=Mock())

    with pytest.raises(ValueError, match="Chat session cursor is invalid."):
        service._decode_session_cursor("bad-cursor")


def test_build_conversation_history_turns_keeps_recent_non_empty_messages() -> None:
    messages = [
        ChatMessage(
            id=uuid4(),
            session_id=uuid4(),
            role=ChatRole.USER,
            content=" First question ",
            citations_json=[],
            tool_calls_json=[],
            created_at=datetime(2026, 3, 20, 10, 1, tzinfo=UTC),
        ),
        ChatMessage(
            id=uuid4(),
            session_id=uuid4(),
            role=ChatRole.ASSISTANT,
            content=" ",
            citations_json=[],
            tool_calls_json=[],
            created_at=datetime(2026, 3, 20, 10, 2, tzinfo=UTC),
        ),
        ChatMessage(
            id=uuid4(),
            session_id=uuid4(),
            role=ChatRole.ASSISTANT,
            content="First answer",
            citations_json=[],
            tool_calls_json=[],
            created_at=datetime(2026, 3, 20, 10, 3, tzinfo=UTC),
        ),
    ]

    history = build_conversation_history_turns(messages)

    assert history == [
        ChatConversationTurn(role="user", content="First question"),
        ChatConversationTurn(role="assistant", content="First answer"),
    ]


def test_build_conversation_history_turns_summarizes_older_turns_when_budget_is_tight() -> None:
    session_id = uuid4()
    messages = [
        ChatMessage(
            id=uuid4(),
            session_id=session_id,
            role=ChatRole.USER,
            content="How does Google Drive sync work across large folders and inherited ACLs?",
            citations_json=[],
            tool_calls_json=[],
            created_at=datetime(2026, 3, 20, 10, 1, tzinfo=UTC),
        ),
        ChatMessage(
            id=uuid4(),
            session_id=session_id,
            role=ChatRole.ASSISTANT,
            content="It starts with a full sync and then uses change tokens plus ACL-aware filtering.",
            citations_json=[],
            tool_calls_json=[],
            created_at=datetime(2026, 3, 20, 10, 2, tzinfo=UTC),
        ),
        ChatMessage(
            id=uuid4(),
            session_id=session_id,
            role=ChatRole.USER,
            content="What happens when parent metadata disappears during a selected-folder change?",
            citations_json=[],
            tool_calls_json=[],
            created_at=datetime(2026, 3, 20, 10, 3, tzinfo=UTC),
        ),
        ChatMessage(
            id=uuid4(),
            session_id=session_id,
            role=ChatRole.ASSISTANT,
            content="Those changes stay non-destructive until scope can be proven again.",
            citations_json=[],
            tool_calls_json=[],
            created_at=datetime(2026, 3, 20, 10, 4, tzinfo=UTC),
        ),
        ChatMessage(
            id=uuid4(),
            session_id=session_id,
            role=ChatRole.USER,
            content="And how are follow-up retries handled after transient failures?",
            citations_json=[],
            tool_calls_json=[],
            created_at=datetime(2026, 3, 20, 10, 5, tzinfo=UTC),
        ),
    ]

    history = build_conversation_history_turns(
        messages,
        limit=5,
        char_budget=420,
        verbatim_turn_limit=2,
    )

    assert len(history) == 3
    assert history[0].role == "user"
    assert history[0].content.startswith("Earlier conversation summary:")
    assert "Google Drive sync work" in history[0].content
    assert history[1] == ChatConversationTurn(
        role="assistant",
        content="Those changes stay non-destructive until scope can be proven again.",
    )
    assert history[2] == ChatConversationTurn(
        role="user",
        content="And how are follow-up retries handled after transient failures?",
    )


def test_build_conversation_history_turns_drops_summary_when_budget_only_fits_recent_turns() -> (
    None
):
    session_id = uuid4()
    messages = [
        ChatMessage(
            id=uuid4(),
            session_id=session_id,
            role=ChatRole.USER,
            content="First long question about incremental sync edge cases and stale cursor handling.",
            citations_json=[],
            tool_calls_json=[],
            created_at=datetime(2026, 3, 20, 10, 1, tzinfo=UTC),
        ),
        ChatMessage(
            id=uuid4(),
            session_id=session_id,
            role=ChatRole.ASSISTANT,
            content="First long answer about periodic full reconciles and ACL enforcement behavior.",
            citations_json=[],
            tool_calls_json=[],
            created_at=datetime(2026, 3, 20, 10, 2, tzinfo=UTC),
        ),
        ChatMessage(
            id=uuid4(),
            session_id=session_id,
            role=ChatRole.USER,
            content="Latest question about retries.",
            citations_json=[],
            tool_calls_json=[],
            created_at=datetime(2026, 3, 20, 10, 3, tzinfo=UTC),
        ),
    ]

    history = build_conversation_history_turns(
        messages,
        limit=3,
        char_budget=80,
        verbatim_turn_limit=1,
    )

    assert history == [ChatConversationTurn(role="user", content="Latest question about retries.")]


def test_build_general_fallback_answer_mentions_model_unavailability() -> None:
    answer = build_general_fallback_answer(message="What is a rollout checklist?")

    assert "selected model is not available" in answer.lower()
