from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session

from app.admin_settings.schemas import LlmAllowedModelInput, LlmProviderUpdateRecord
from app.admin_settings.service import AdminSettingsService
from app.auth.service import CurrentActor, ensure_actor_persisted
from app.chat.providers import ChatCitationRecord, ChatGenerationResult
from app.chat.service import ChatService
from app.db.base import Base
from app.db.models import ChatMessage, ChatRole, ChatSession


@compiles(JSONB, "sqlite")
def compile_jsonb_for_test(type_, compiler, **kwargs):
    return "JSON"


class Provider:
    def __init__(self):
        self.calls = []

    def is_enabled(self):
        return True

    def supports_web_search(self):
        return True

    def generate_general_answer(self, **kwargs):
        self.calls.append(kwargs)
        return ChatGenerationResult(answer="Hello again", provider="openai", model="test-model")

    def generate_general_answer_with_web_search(self, **kwargs):
        self.calls.append(kwargs)
        return ChatGenerationResult(
            answer="A web answer [1]",
            provider="openai",
            model="test-model",
            citations=(
                ChatCitationRecord(
                    kind="web",
                    title="Web source",
                    source_url="https://example.com",
                    snippet="Web result",
                ),
            ),
        )


@pytest.fixture
def chat_state(monkeypatch):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        actor = ensure_actor_persisted(
            session,
            CurrentActor(
                email="alice@example.com",
                display_name="Alice",
                identity_provider="development",
                is_admin=True,
                is_auditor=False,
                principal_ids=[],
            ),
        )
        settings = AdminSettingsService(session)
        settings.update_llm_provider_registry(
            providers=[
                LlmProviderUpdateRecord(
                    provider_id="openai",
                    enabled=True,
                    api_key="test-secret",
                    allowed_models=[
                        LlmAllowedModelInput(key="one", model_id="test-model", label="First model"),
                        LlmAllowedModelInput(
                            key="two", model_id="other-model", label="Second model"
                        ),
                    ],
                )
            ],
            user_model_selection_enabled=True,
            default_model_key="one",
            actor=actor,
            request_id="settings-test",
        )
        provider = Provider()
        monkeypatch.setattr(
            "app.chat.service.build_chat_provider_from_configuration", lambda _: provider
        )
        service = ChatService(session=session, provider=provider)
        yield session, actor, service, provider
    engine.dispose()


def test_model_selection_conversation_history_and_ownership_remain(chat_state):
    session, actor, service, provider = chat_state
    options = service.get_chat_settings()
    assert options.user_model_selection_enabled is True
    public_settings = (
        AdminSettingsService(session).get_llm_provider_registry_summary().model_dump_json()
    )
    assert "test-secret" not in public_settings
    assert [model.key for model in options.available_models] == ["one", "two"]
    thread = service.create_session(actor=actor, model_key="two")
    assert thread.selected_model_key == "two"
    result = service.answer_question(
        session_id=UUID(thread.id),
        message="Hello there",
        chat_mode="general",
        actor=actor,
        request_id="first",
    )
    assert result.answer == "Hello again"
    events = list(
        service.stream_answer_question(
            session_id=UUID(thread.id),
            message="Remember me?",
            chat_mode="general",
            actor=actor,
            request_id="second",
        )
    )
    assert events[0][0] == "run.started"
    assert events[-1][0] == "run.completed"
    assert [turn.content for turn in provider.calls[-1]["conversation_history"]] == [
        "Hello there",
        "Hello again",
    ]
    detail = service.get_session_detail(session_id=UUID(thread.id), actor=actor)
    assert [message.role for message in detail.messages] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]
    assert detail.selected_model_key == "two"
    service.update_session(
        session_id=UUID(thread.id), actor=actor, title="My chat", model_key="one"
    )
    assert service.list_sessions(actor=actor).items[0].title == "My chat"
    other = ensure_actor_persisted(
        session,
        CurrentActor(
            email="bob@example.com",
            display_name="Bob",
            identity_provider="development",
            is_admin=False,
            is_auditor=False,
            principal_ids=[],
        ),
    )
    with pytest.raises(ValueError, match="not found"):
        service.get_session_detail(session_id=UUID(thread.id), actor=other)


def test_old_chats_open_in_general_mode_without_indexed_sources(chat_state):
    session, actor, service, provider = chat_state
    thread = service.create_session(actor=actor)
    model = session.get(ChatSession, UUID(thread.id))
    assert model is not None
    model.chat_mode = "grounded"
    model.connector_types_json = ["jira"]
    session.add(
        ChatMessage(
            session_id=model.id,
            role=ChatRole.ASSISTANT,
            content="An old answer",
            created_at=datetime.now(UTC),
            citations_json=[
                {"kind": "retrieval", "title": "Private document", "snippet": "Old snippet"}
            ],
            tool_calls_json=[{"tool_name": "jira_update"}],
        )
    )
    session.commit()
    detail = service.get_session_detail(session_id=model.id, actor=actor)
    assert detail.chat_mode == "general"
    assert detail.connector_types == []
    assert detail.messages[0].citations == []
    assert detail.messages[0].tool_calls == []
    assert detail.messages[0].content == "An old answer"


def test_web_search_option_and_sources_remain(chat_state):
    session, actor, service, provider = chat_state
    thread = service.create_session(actor=actor)
    response = service.answer_question(
        session_id=UUID(thread.id),
        message="Search the web",
        chat_mode="general",
        web_search_enabled=True,
        actor=actor,
        request_id="web",
    )
    assert response.answer_mode == "provider_general_web"
    assert response.citations[0].source_url == "https://example.com"
    assert (
        service.get_session_detail(session_id=UUID(thread.id), actor=actor)
        .messages[-1]
        .citations[0]
        .kind
        == "web"
    )
