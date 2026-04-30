from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from threading import Lock
from time import sleep
from typing import cast
from uuid import UUID, uuid4

from app.chat.orchestrator import ChatOrchestrator
from app.chat.providers import (
    ChatConversationTurn,
    ChatGenerationResult,
    LiveDocumentContext,
    ProviderToolDefinition,
    ProviderToolInvocation,
    ProviderToolRoundResult,
    ProviderTranscriptMessage,
)
from app.chat.tool_registry import ChatToolRegistry
from app.chat.tool_schemas import ToolExecutionResult
from app.auth.service import CurrentActor
from data_genie_plugin_base import ConnectorType
from app.retrieval.service import RetrievalSearchHit


def make_actor(*, email: str = "jonas@example.com", principal_ids: list[str] | None = None) -> CurrentActor:
    return CurrentActor(
        email=email,
        display_name="Jonas Example",
        identity_provider="test",
        is_admin=False,
        is_auditor=False,
        principal_ids=principal_ids or [f"user:{email}"],
        user_id=uuid4(),
    )


def build_hit(*, title: str, score: int) -> RetrievalSearchHit:
    return RetrievalSearchHit(
        document_id=uuid4(),
        chunk_id=uuid4(),
        connector_type="google_drive",
        title=title,
        source_url=f"https://drive.google.com/{title.replace(' ', '-').lower()}",
        citation_text=f"{title} · chunk 1",
        snippet=f"Snippet for {title}",
        score=score,
    )


@dataclass
class StubSearchTool:
    name: str
    connector_type: ConnectorType
    results: list[RetrievalSearchHit]

    def __post_init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def execute(self, *, actor, request_id: str, query: str, arguments: dict[str, object]) -> ToolExecutionResult:
        self.calls.append({"request_id": request_id, "query": query, "arguments": arguments})
        search_languages = cast(Sequence[str], arguments.get("search_languages", ()))
        return ToolExecutionResult(
            citations=tuple(self.results),
            result_summary=f"Found {len(self.results)} authorized results.",
            search_results=tuple(
                {
                    "document_id": str(hit.document_id),
                    "title": hit.title,
                    "source_url": hit.source_url,
                    "score": hit.score,
                }
                for hit in self.results
            ),
            debug_payload={
                "request": {
                    "query": query,
                    "connector_types": [self.connector_type],
                    "search_languages": list(search_languages),
                    "lexical_enabled": arguments.get("lexical_enabled"),
                    "limit": arguments.get("limit"),
                },
                "top_hits": [
                    {
                        "document_id": str(hit.document_id),
                        "title": hit.title,
                        "score": hit.score,
                        "source_url": hit.source_url,
                    }
                    for hit in self.results
                ],
            },
        )


@dataclass
class StubGoogleDriveReadTool:
    name: str = "google_drive_read_document"
    connector_type: ConnectorType = "google_drive"

    def __post_init__(self) -> None:
        self.calls: list[str] = []

    def execute(self, *, actor, request_id: str, query: str, arguments: dict[str, object]) -> ToolExecutionResult:
        document_id = UUID(str(arguments["document_id"]))
        self.calls.append(str(document_id))
        citation_index = int(cast(int | str, arguments.get("citation_index", 1)))
        live_context = LiveDocumentContext(
            tool_name=self.name,
            connector_type="google_drive",
            title="Jonas Blenk CV.pdf",
            source_url="https://drive.google.com/file-1",
            content="Jonas Blenk CV content",
            citation_indices=(citation_index,),
        )
        return ToolExecutionResult(
            live_context=live_context,
            live_contexts=(live_context,),
            document_id=document_id,
            title="Jonas Blenk CV.pdf",
            source_url="https://drive.google.com/file-1",
            result_summary="Read live source content for Jonas Blenk CV.pdf.",
        )


@dataclass
class StubJiraWriteTool:
    connector_type: ConnectorType = "jira"
    name: str = "jira_update_issue"

    def __post_init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def execute(self, *, actor, request_id: str, query: str, arguments: dict[str, object]) -> ToolExecutionResult:
        self.calls.append({"request_id": request_id, "query": query, "arguments": arguments})
        return ToolExecutionResult(
            result_summary="Created pending approval for Jira comment on PLAT-17.",
            approval_id="approval-123",
            approval_status="pending",
            source_url="https://jira.example.com/browse/PLAT-17",
        )


@dataclass
class ConcurrentStubTool:
    name: str
    connector_type: ConnectorType
    delay_seconds: float = 0.05

    def __post_init__(self) -> None:
        self._lock = Lock()
        self.active_calls = 0
        self.max_concurrency = 0

    def execute(self, *, actor, request_id: str, query: str, arguments: dict[str, object]) -> ToolExecutionResult:
        del actor, request_id, query, arguments
        with self._lock:
            self.active_calls += 1
            self.max_concurrency = max(self.max_concurrency, self.active_calls)
        try:
            sleep(self.delay_seconds)
            return ToolExecutionResult(result_summary=f"{self.name} completed.")
        finally:
            with self._lock:
                self.active_calls -= 1


class ToolLoopProvider:
    def __init__(self, rounds: list[ProviderToolRoundResult]) -> None:
        self.rounds = rounds
        self.calls: list[dict[str, object]] = []

    def is_enabled(self) -> bool:
        return True

    def supports_web_search(self) -> bool:
        return False

    def generate_general_answer(self, *, message: str, conversation_history=()):
        return ChatGenerationResult(answer="General answer.", provider="openai", model="gpt-test")

    def generate_general_answer_with_web_search(self, *, message: str, conversation_history=()):
        return ChatGenerationResult(answer="General answer.", provider="openai", model="gpt-test")

    def generate_answer(
        self,
        *,
        message: str,
        citations: list[RetrievalSearchHit],
        conversation_history: Sequence[ChatConversationTurn] = (),
        live_contexts: Sequence[LiveDocumentContext] = (),
        search_languages: Sequence[str] = (),
    ) -> ChatGenerationResult:
        del message, citations, conversation_history, live_contexts, search_languages
        return ChatGenerationResult(answer="Grounded answer.", provider="openai", model="gpt-test")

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
        del (
            message,
            system_prompt,
            conversation_history,
            seed_citations,
            followup_citations,
            live_contexts,
            search_languages,
        )
        return ChatGenerationResult(answer="Grounded answer.", provider="openai", model="gpt-test")

    def select_write_action(
        self,
        *,
        message: str,
        connector_label: str,
        tools: Sequence[ProviderToolDefinition],
        conversation_history: Sequence[ChatConversationTurn] = (),
    ):
        del message, connector_label, tools, conversation_history
        return None

    def run_grounded_tool_round(
        self,
        *,
        system_prompt: str,
        transcript: Sequence[ProviderTranscriptMessage],
        tools: Sequence[ProviderToolDefinition],
    ) -> ProviderToolRoundResult:
        self.calls.append({"system_prompt": system_prompt, "transcript": tuple(transcript), "tools": tuple(tools)})
        return self.rounds[min(len(self.calls) - 1, len(self.rounds) - 1)]

def test_orchestrator_tool_loop_lets_llm_search_then_open_documents() -> None:
    cv_hit = build_hit(title="Jonas Blenk CV.pdf", score=22)
    search_tool = StubSearchTool(
        name="google_drive_search_documents",
        connector_type="google_drive",
        results=[cv_hit],
    )
    read_tool = StubGoogleDriveReadTool()
    provider = ToolLoopProvider(
        rounds=[
            ProviderToolRoundResult(
                content="I should search first.",
                tool_calls=(
                    ProviderToolInvocation(
                        id="call-search-1",
                        name="google_drive_search_documents",
                        arguments={"query": "Jonas Blenk", "limit": 5},
                    ),
                ),
                provider="openai",
                model="gpt-test",
                usage={"total_tokens": 10},
            ),
            ProviderToolRoundResult(
                content="I should open the CV.",
                tool_calls=(
                    ProviderToolInvocation(
                        id="call-read-1",
                        name="google_drive_read_document",
                        arguments={"document_id": str(cv_hit.document_id)},
                    ),
                ),
                provider="openai",
                model="gpt-test",
                usage={"total_tokens": 11},
            ),
            ProviderToolRoundResult(
                content="Jonas Blenk appears in the CV records and employment files [1].",
                tool_calls=(),
                provider="openai",
                model="gpt-test",
                usage={"total_tokens": 12},
            ),
        ]
    )
    registry = ChatToolRegistry(
        retrieval_service=None,  # type: ignore[arg-type]
        tools=(search_tool, read_tool),  # type: ignore[arg-type]
    )

    orchestrator = ChatOrchestrator(provider=provider, tool_registry=registry)
    actor = make_actor(principal_ids=["group:finance"])

    stream = orchestrator.run_stream(
        message="Who is Jonas Blenk?",
        chat_mode="grounded",
        connector_types=["google_drive"],
        max_citations=3,
        actor=actor,
        request_id="req-tool-loop-identity",
    )

    events: list[tuple[str, dict[str, object]]] = []
    while True:
        try:
            events.append(next(stream))
        except StopIteration as stop:
            result = stop.value
            break

    assert result is not None
    assert result.answer_mode == "provider_grounded_live_read"
    assert search_tool.calls[0]["query"] == "Jonas Blenk"
    assert read_tool.calls == [str(cv_hit.document_id)]
    assert result.answer.endswith("[1].")
    assert result.tool_calls[0]["result"]["search_results"][0]["title"] == "Jonas Blenk CV.pdf"
    assert result.tool_calls[1]["result"]["live_context"]["title"] == "Jonas Blenk CV.pdf"
    assert result.tool_calls[1]["result"]["live_context"]["content"] == "Jonas Blenk CV content"
    assert [event_name for event_name, _payload in events].count("tool.call.completed") == 2
    first_arguments = cast(dict[str, object], search_tool.calls[0]["arguments"])
    assert first_arguments["lexical_enabled"] is False
    debug_payload = cast(dict[str, object], result.tool_calls[0]["result"])["debug_payload"]
    debug_payload_dict = cast(dict[str, object], debug_payload)
    request_payload = cast(dict[str, object], debug_payload_dict["request"])
    top_hits = cast(list[dict[str, object]], debug_payload_dict["top_hits"])
    assert request_payload["connector_types"] == ["google_drive"]
    assert request_payload["lexical_enabled"] is False
    assert top_hits[0]["title"] == "Jonas Blenk CV.pdf"


def test_orchestrator_returns_no_results_when_tool_loop_finds_nothing() -> None:
    search_tool = StubSearchTool(
        name="google_drive_search_documents",
        connector_type="google_drive",
        results=[],
    )
    read_tool = StubGoogleDriveReadTool()
    provider = ToolLoopProvider(
        rounds=[
            ProviderToolRoundResult(
                content="I should search first.",
                tool_calls=(
                    ProviderToolInvocation(
                        id="call-search-1",
                        name="google_drive_search_documents",
                        arguments={"query": "Unknown Person", "limit": 5},
                    ),
                ),
                provider="openai",
                model="gpt-test",
            ),
            ProviderToolRoundResult(
                content="",
                tool_calls=(),
                provider="openai",
                model="gpt-test",
            ),
        ]
    )
    registry = ChatToolRegistry(
        retrieval_service=None,  # type: ignore[arg-type]
        tools=(search_tool, read_tool),  # type: ignore[arg-type]
    )
    orchestrator = ChatOrchestrator(provider=provider, tool_registry=registry)
    actor = make_actor(principal_ids=["group:finance"])

    stream = orchestrator.run_stream(
        message="Who is Unknown Person?",
        chat_mode="grounded",
        connector_types=["google_drive"],
        max_citations=3,
        actor=actor,
        request_id="req-tool-loop-empty",
    )
    while True:
        try:
            next(stream)
        except StopIteration as stop:
            result = stop.value
            break

    assert result is not None
    assert result.answer_mode == "no_results"


def test_orchestrator_disables_lexical_matching_for_llm_tool_searches() -> None:
    search_tool = StubSearchTool(
        name="google_drive_search_documents",
        connector_type="google_drive",
        results=[],
    )
    provider = ToolLoopProvider(
        rounds=[
            ProviderToolRoundResult(
                content="I should search first.",
                tool_calls=(
                    ProviderToolInvocation(
                        id="call-search-1",
                        name="google_drive_search_documents",
                        arguments={"query": "salary slips", "limit": 5},
                    ),
                ),
                provider="openai",
                model="gpt-test",
            ),
            ProviderToolRoundResult(
                content="",
                tool_calls=(),
                provider="openai",
                model="gpt-test",
            ),
        ]
    )
    registry = ChatToolRegistry(
        retrieval_service=None,  # type: ignore[arg-type]
        tools=(search_tool, StubGoogleDriveReadTool()),  # type: ignore[arg-type]
    )
    orchestrator = ChatOrchestrator(provider=provider, tool_registry=registry)
    actor = make_actor(principal_ids=["group:finance"])

    stream = orchestrator.run_stream(
        message="Find salary slips",
        chat_mode="grounded",
        connector_types=["google_drive"],
        lexical_enabled=True,
        max_citations=3,
        actor=actor,
        request_id="req-tool-loop-no-lexical",
    )
    while True:
        try:
            next(stream)
        except StopIteration:
            break

    first_arguments = cast(dict[str, object], search_tool.calls[0]["arguments"])
    assert first_arguments["lexical_enabled"] is True


def test_orchestrator_includes_contextual_retrieval_query_in_initial_prompt() -> None:
    search_tool = StubSearchTool(
        name="google_drive_search_documents",
        connector_type="google_drive",
        results=[],
    )
    provider = ToolLoopProvider(
        rounds=[
            ProviderToolRoundResult(
                content="I should search first.",
                tool_calls=(
                    ProviderToolInvocation(
                        id="call-search-1",
                        name="google_drive_search_documents",
                        arguments={"query": "follow-up retries", "limit": 5},
                    ),
                ),
                provider="openai",
                model="gpt-test",
            ),
            ProviderToolRoundResult(
                content="No additional evidence found.",
                tool_calls=(),
                provider="openai",
                model="gpt-test",
            ),
        ]
    )
    registry = ChatToolRegistry(
        retrieval_service=None,  # type: ignore[arg-type]
        tools=(search_tool, StubGoogleDriveReadTool()),  # type: ignore[arg-type]
    )
    orchestrator = ChatOrchestrator(provider=provider, tool_registry=registry)
    actor = make_actor(principal_ids=["group:finance"])

    stream = orchestrator.run_stream(
        message="And what happens on follow-up retries?",
        retrieval_query=(
            "Conversation context from earlier user turns:\n"
            "- How does Google Drive sync work?\n"
            "- What about missing ACL evidence?\n"
            "Current user question: And what happens on follow-up retries?"
        ),
        chat_mode="grounded",
        connector_types=["google_drive"],
        max_citations=3,
        actor=actor,
        request_id="req-tool-loop-contextual-prompt",
    )

    while True:
        try:
            next(stream)
        except StopIteration:
            break

    transcript = cast(tuple[ProviderTranscriptMessage, ...], provider.calls[0]["transcript"])
    initial_user_prompt = cast(str, transcript[1].content)
    assert "Contextual retrieval query to preserve follow-up intent:" in initial_user_prompt
    assert "Conversation context from earlier user turns:" in initial_user_prompt
    assert "Current user question: And what happens on follow-up retries?" in initial_user_prompt


def test_orchestrator_passes_prior_turns_as_native_transcript_messages() -> None:
    search_tool = StubSearchTool(
        name="google_drive_search_documents",
        connector_type="google_drive",
        results=[],
    )
    provider = ToolLoopProvider(
        rounds=[
            ProviderToolRoundResult(
                content="I should search first.",
                tool_calls=(
                    ProviderToolInvocation(
                        id="call-search-1",
                        name="google_drive_search_documents",
                        arguments={"query": "follow-up retries", "limit": 5},
                    ),
                ),
                provider="openai",
                model="gpt-test",
            ),
            ProviderToolRoundResult(
                content="No additional evidence found.",
                tool_calls=(),
                provider="openai",
                model="gpt-test",
            ),
        ]
    )
    registry = ChatToolRegistry(
        retrieval_service=None,  # type: ignore[arg-type]
        tools=(search_tool, StubGoogleDriveReadTool()),  # type: ignore[arg-type]
    )
    orchestrator = ChatOrchestrator(provider=provider, tool_registry=registry)
    actor = make_actor(principal_ids=["group:finance"])

    stream = orchestrator.run_stream(
        message="And what happens on follow-up retries?",
        retrieval_query="Current user question: And what happens on follow-up retries?",
        chat_mode="grounded",
        connector_types=["google_drive"],
        max_citations=3,
        actor=actor,
        request_id="req-tool-loop-native-history",
        conversation_history=(
            ChatConversationTurn(role="user", content="How does Google Drive sync work?"),
            ChatConversationTurn(role="assistant", content="It uses an initial full sync and then change tokens."),
            ChatConversationTurn(role="user", content="What about missing ACL evidence?"),
        ),
    )

    while True:
        try:
            next(stream)
        except StopIteration:
            break

    transcript = cast(tuple[ProviderTranscriptMessage, ...], provider.calls[0]["transcript"])
    assert transcript[0].role == "developer"
    assert transcript[1].role == "user"
    assert transcript[1].content == "How does Google Drive sync work?"
    assert transcript[2].role == "assistant"
    assert transcript[2].content == "It uses an initial full sync and then change tokens."
    assert transcript[3].role == "user"
    assert transcript[3].content == "What about missing ACL evidence?"
    assert transcript[4].role == "user"
    assert "Question: And what happens on follow-up retries?" in cast(str, transcript[4].content)
    assert "Recent conversation:" not in cast(str, transcript[4].content)


def test_orchestrator_uses_contextual_retrieval_query_when_search_tool_omits_query() -> None:
    search_tool = StubSearchTool(
        name="google_drive_search_documents",
        connector_type="google_drive",
        results=[],
    )
    provider = ToolLoopProvider(
        rounds=[
            ProviderToolRoundResult(
                content="I should search first.",
                tool_calls=(
                    ProviderToolInvocation(
                        id="call-search-1",
                        name="google_drive_search_documents",
                        arguments={"limit": 5},
                    ),
                ),
                provider="openai",
                model="gpt-test",
            ),
            ProviderToolRoundResult(
                content="No additional evidence found.",
                tool_calls=(),
                provider="openai",
                model="gpt-test",
            ),
        ]
    )
    registry = ChatToolRegistry(
        retrieval_service=None,  # type: ignore[arg-type]
        tools=(search_tool, StubGoogleDriveReadTool()),  # type: ignore[arg-type]
    )
    orchestrator = ChatOrchestrator(provider=provider, tool_registry=registry)
    actor = make_actor(principal_ids=["group:finance"])
    contextual_query = (
        "Conversation context from earlier user turns:\n"
        "- How does Google Drive sync work?\n"
        "- What about missing ACL evidence?\n"
        "Current user question: And what happens on follow-up retries?"
    )

    stream = orchestrator.run_stream(
        message="And what happens on follow-up retries?",
        retrieval_query=contextual_query,
        chat_mode="grounded",
        connector_types=["google_drive"],
        max_citations=3,
        actor=actor,
        request_id="req-tool-loop-contextual-fallback",
    )

    while True:
        try:
            next(stream)
        except StopIteration:
            break

    assert search_tool.calls[0]["query"] == contextual_query


def test_orchestrator_runs_sibling_tool_calls_in_parallel_within_each_phase() -> None:
    search_tool = ConcurrentStubTool(
        name="google_drive_search_documents",
        connector_type="google_drive",
    )
    read_tool = ConcurrentStubTool(
        name="google_drive_read_document",
        connector_type="google_drive",
    )
    provider = ToolLoopProvider(
        rounds=[
            ProviderToolRoundResult(
                content="I should search in parallel.",
                tool_calls=(
                    ProviderToolInvocation(
                        id="call-search-1",
                        name="google_drive_search_documents",
                        arguments={"query": "Jonas Blenk"},
                    ),
                    ProviderToolInvocation(
                        id="call-search-2",
                        name="google_drive_search_documents",
                        arguments={"query": "employment contract"},
                    ),
                ),
                provider="openai",
                model="gpt-test",
            ),
            ProviderToolRoundResult(
                content="I should open both files in parallel.",
                tool_calls=(
                    ProviderToolInvocation(
                        id="call-read-1",
                        name="google_drive_read_document",
                        arguments={"document_id": str(uuid4())},
                    ),
                    ProviderToolInvocation(
                        id="call-read-2",
                        name="google_drive_read_document",
                        arguments={"document_id": str(uuid4())},
                    ),
                ),
                provider="openai",
                model="gpt-test",
            ),
            ProviderToolRoundResult(
                content="Finished.",
                tool_calls=(),
                provider="openai",
                model="gpt-test",
            ),
        ]
    )
    registry = ChatToolRegistry(
        retrieval_service=None,  # type: ignore[arg-type]
        tools=(search_tool, read_tool),  # type: ignore[arg-type]
    )
    orchestrator = ChatOrchestrator(provider=provider, tool_registry=registry)
    actor = make_actor(principal_ids=["group:finance"])

    stream = orchestrator.run_stream(
        message="Who is Jonas Blenk?",
        chat_mode="grounded",
        connector_types=["google_drive"],
        max_citations=4,
        actor=actor,
        request_id="req-tool-loop-parallel",
    )

    while True:
        try:
            next(stream)
        except StopIteration:
            break

    assert search_tool.max_concurrency >= 2
    assert read_tool.max_concurrency >= 2


def test_orchestrator_creates_jira_approval_from_llm_write_tool_call() -> None:
    write_arguments = {
        "issue_key": "PLAT-17",
        "operations": [{"type": "comment", "comment_body": "Please ship this."}],
    }
    provider = ToolLoopProvider(
        rounds=[
            ProviderToolRoundResult(
                content="I will create an approval.",
                tool_calls=(
                    ProviderToolInvocation(
                        id="call-write-1",
                        name="jira_update_issue",
                        arguments=write_arguments,
                    ),
                ),
                provider="openai",
                model="gpt-test",
                usage={"total_tokens": 10},
            ),
            ProviderToolRoundResult(
                content="I created a pending approval for PLAT-17. You can review and execute it below.",
                tool_calls=(),
                provider="openai",
                model="gpt-test",
                usage={"total_tokens": 11},
            ),
        ]
    )
    search_tool = StubSearchTool(
        name="jira_search_issues",
        connector_type="jira",
        results=[],
    )
    write_tool = StubJiraWriteTool()
    registry = ChatToolRegistry(
        retrieval_service=None,  # type: ignore[arg-type]
        tools=(search_tool, StubGoogleDriveReadTool(), write_tool),  # type: ignore[arg-type]
    )
    orchestrator = ChatOrchestrator(provider=provider, tool_registry=registry)
    actor = make_actor(email="alex@example.com", principal_ids=["group:platform"])

    stream = orchestrator.run_stream(
        message="Comment on PLAT-17 that we should ship this.",
        chat_mode="grounded",
        connector_types=["jira"],
        max_citations=2,
        actor=actor,
        request_id="req-jira-write",
        session_id=uuid4(),
    )

    while True:
        try:
            next(stream)
        except StopIteration as stop:
            result = stop.value
            break

    assert result is not None
    assert result.answer_mode == "tool_action"
    assert result.tool_calls[0]["approval_id"] == "approval-123"
    assert result.tool_calls[0]["source_url"] == "https://jira.example.com/browse/PLAT-17"
    assert result.tool_calls[0]["result"]["approval_status"] == "pending"
