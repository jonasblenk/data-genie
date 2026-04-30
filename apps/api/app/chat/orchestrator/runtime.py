from __future__ import annotations

from collections.abc import Generator, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import re
from time import monotonic
from typing import Any
from uuid import UUID

from app.auth.service import CurrentActor
from app.chat.helpers import build_general_fallback_answer, build_grounded_answer, dedupe_retrieval_hits_by_document
from app.chat.providers import (
    ChatCitationRecord,
    ChatConversationTurn,
    ChatProvider,
    ProviderToolDefinition,
    ProviderTranscriptMessage,
)

from app.chat.streaming import chunk_text_for_stream
from app.chat.system_prompt import build_grounded_system_prompt
from app.chat.tool_registry import ChatToolRegistry
from app.chat.tool_schemas import ChatOrchestrationResult, ToolCallRecord, utcnow
from data_genie_plugin_base import ConnectorType
from app.retrieval.service import RetrievalSearchHit
from data_genie_plugin_base.api_runtime import get_plugin_registry


@dataclass(slots=True)
class ChatOrchestrator:
    provider: ChatProvider
    tool_registry: ChatToolRegistry | None = None
    iterative_search_enabled: bool = False

    def run_stream(
        self,
        *,
        message: str,
        retrieval_query: str | None = None,
        chat_mode: str,
        connector_types: Sequence[ConnectorType],
        search_languages: Sequence[str] = (),
        lexical_enabled: bool = False,
        web_search_enabled: bool = False,
        max_citations: int,
        actor: CurrentActor,
        request_id: str,
        session_id: UUID | None = None,
        conversation_history: Sequence[ChatConversationTurn] = (),
    ) -> Generator[tuple[str, dict[str, object]], None, ChatOrchestrationResult]:
        started_at = monotonic()
        run_id = request_id
        normalized_message = message.strip()
        yield "run.started", {
            "run_id": run_id,
            "session_id": None if session_id is None else str(session_id),
            "chat_mode": chat_mode,
            "connector_types": [connector_type for connector_type in connector_types],
            "web_search_enabled": web_search_enabled,
        }

        if chat_mode == "general":
            del retrieval_query
            result = self._run_general(
                message=normalized_message,
                conversation_history=conversation_history,
                web_search_enabled=web_search_enabled,
                started_at=started_at,
            )
            for chunk in chunk_text_for_stream(result.answer):
                yield "answer.chunk", {
                    "run_id": run_id,
                    "session_id": None if session_id is None else str(session_id),
                    "content": chunk,
                }
            yield "answer.completed", self._build_answer_completed_payload(
                run_id=run_id,
                session_id=session_id,
                result=result,
            )
            return result

        result = yield from self._run_grounded_tool_loop(
            message=normalized_message,
            retrieval_query=retrieval_query,
            connector_types=connector_types,
            search_languages=search_languages,
            lexical_enabled=lexical_enabled,
            max_citations=max_citations,
            actor=actor,
            request_id=request_id,
            run_id=run_id,
            session_id=session_id,
            conversation_history=conversation_history,
            started_at=started_at,
        )
        if result is not None:
            return result

        fallback = ChatOrchestrationResult(
            message=normalized_message,
            answer=build_grounded_answer(message=normalized_message, hits=[]),
            answer_mode="no_results",
            citations=(),
            tool_calls=(),
            generation_error="Grounded tool loop did not produce a final answer.",
            response_duration_seconds=round(monotonic() - started_at, 3),
        )
        for chunk in chunk_text_for_stream(fallback.answer):
            yield "answer.chunk", {
                "run_id": run_id,
                "session_id": None if session_id is None else str(session_id),
                "content": chunk,
            }
        yield "answer.completed", self._build_answer_completed_payload(
            run_id=run_id,
            session_id=session_id,
            result=fallback,
        )
        return fallback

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
            answer_mode="provider_general_web" if web_search_enabled and self.provider.supports_web_search() else "provider_general",
            citations=tuple(generation.citations),
            tool_calls=(),
            generation_provider=generation.provider,
            generation_model=generation.model,
            generation_usage=generation.usage,
            generation_error=None,
            response_duration_seconds=round(monotonic() - started_at, 3),
            llm_debug=generation.debug_payload,
        )

    def _run_grounded_tool_loop(
        self,
        *,
        message: str,
        retrieval_query: str | None,
        connector_types: Sequence[ConnectorType],
        search_languages: Sequence[str],
        lexical_enabled: bool,
        max_citations: int,
        actor: CurrentActor,
        request_id: str,
        run_id: str,
        session_id: UUID | None,
        conversation_history: Sequence[ChatConversationTurn],
        started_at: float,
    ) -> Generator[tuple[str, dict[str, object]], None, ChatOrchestrationResult | None]:
        if self.tool_registry is None or not self.provider.is_enabled() or not hasattr(self.provider, "run_grounded_tool_round"):
            return None
        tool_registry = self.tool_registry

        system_prompt = self._build_grounded_tool_loop_system_prompt(
            connector_types=connector_types,
            search_languages=search_languages,
        )
        initial_user_prompt = self._build_grounded_tool_loop_user_prompt(
            message=message,
            retrieval_query=retrieval_query,
            search_languages=search_languages,
        )
        transcript: list[ProviderTranscriptMessage] = self._build_grounded_tool_loop_transcript(
            system_prompt=system_prompt,
            conversation_history=conversation_history,
            initial_user_prompt=initial_user_prompt,
        )
        tool_definitions = self._build_grounded_tool_definitions(
            connector_types=connector_types,
        )
        collected_hits: list[RetrievalSearchHit] = []
        citation_index_by_document_id: dict[UUID, int] = {}
        tool_call_records: list[ToolCallRecord] = []
        live_reads = 0
        round_trip_count = 0
        round_debug_records: list[dict] = []
        generation_provider: str | None = None
        generation_model: str | None = None
        generation_usage: dict[str, int] | None = None
        generation_error: str | None = None

        for _round_index in range(8):
            round_trip_count += 1
            round_result = self.provider.run_grounded_tool_round(
                system_prompt=system_prompt,
                transcript=tuple(transcript),
                tools=tool_definitions,
            )
            generation_provider = round_result.provider
            generation_model = round_result.model
            generation_usage = round_result.usage
            round_debug_records.append({
                "round": round_trip_count,
                "content": round_result.content,
                "tool_calls_requested": [tc.name for tc in round_result.tool_calls] if round_result.tool_calls else [],
            })

            if round_result.tool_calls:
                transcript.append(
                    ProviderTranscriptMessage(
                        role="assistant",
                        content=round_result.content,
                        tool_calls=tuple(round_result.tool_calls),
                    )
                )
                transcript_len_after_assistant = len(transcript)
                current_phase: str | None = None
                current_batch: list[tuple[int, Any, str]] = []
                for tool_index, tool_call in enumerate(round_result.tool_calls):
                    tool_kind = tool_registry.get_tool_kind(tool_call.name)
                    if tool_kind == "search" or "search" in tool_call.name:
                        phase = "search"
                    elif tool_kind == "write":
                        phase = "approval_request"
                    else:
                        phase = "live_read"
                    if current_phase is None or phase == current_phase:
                        current_phase = phase
                        current_batch.append((tool_index, tool_call, phase))
                        continue
                    live_reads += yield from self._run_grounded_tool_batch(
                        batch=current_batch,
                        actor=actor,
                        request_id=request_id,
                        message=message,
                        retrieval_query=retrieval_query,
                        search_languages=search_languages,
                        lexical_enabled=lexical_enabled,
                        citation_index_by_document_id=citation_index_by_document_id,
                        collected_hits=collected_hits,
                        run_id=run_id,
                        session_id=session_id,
                        transcript=transcript,
                        tool_call_records=tool_call_records,
                    )
                    current_batch = [(tool_index, tool_call, phase)]
                    current_phase = phase
                if current_batch:
                    live_reads += yield from self._run_grounded_tool_batch(
                        batch=current_batch,
                        actor=actor,
                        request_id=request_id,
                        message=message,
                        retrieval_query=retrieval_query,
                        search_languages=search_languages,
                        lexical_enabled=lexical_enabled,
                        citation_index_by_document_id=citation_index_by_document_id,
                        collected_hits=collected_hits,
                        run_id=run_id,
                        session_id=session_id,
                        transcript=transcript,
                        tool_call_records=tool_call_records,
                    )
                tool_responses = [
                    {
                        "tool_call_id": msg.tool_call_id,
                        "content": msg.content or "",
                    }
                    for msg in transcript[transcript_len_after_assistant:]
                    if msg.role == "tool"
                ]
                round_debug_records[-1]["tool_responses"] = tool_responses
                continue

            final_hits = dedupe_retrieval_hits_by_document(collected_hits, limit=max_citations if max_citations > 0 else None)
            answer = (round_result.content or "").strip()
            if not answer:
                generation_error = "Provider returned an empty assistant message."
                answer = build_grounded_answer(
                    message=message,
                    hits=final_hits,
                    fallback_reason="not_configured",
                )

            answer = self._sanitize_provider_answer(answer, citation_count=len(final_hits))

            if any(r.phase == "approval_request" for r in tool_call_records):
                answer_mode = "tool_action"
            elif live_reads > 0:
                answer_mode = "provider_grounded_live_read"
            elif not final_hits:
                answer_mode = "no_results"
            else:
                answer_mode = "provider_grounded"

            result = ChatOrchestrationResult(
                message=message,
                answer=answer,
                answer_mode=answer_mode,
                citations=tuple(ChatCitationRecord.from_retrieval_hit(hit) for hit in final_hits),
                tool_calls=tuple(record.to_dict() for record in tool_call_records),
                generation_provider=generation_provider,
                generation_model=generation_model,
                generation_usage=generation_usage,
                generation_error=generation_error,
                response_duration_seconds=round(monotonic() - started_at, 3),
                llm_debug={
                    "mode": "tool_loop",
                    "developer_prompt": system_prompt,
                    "user_prompt": initial_user_prompt,
                    "round_trip_count": round_trip_count,
                    "tool_call_count": len(tool_call_records),
                    "live_read_count": live_reads,
                    "tool_calls": [self._build_tool_call_debug_record(record) for record in tool_call_records],
                    "rounds": round_debug_records,
                },
            )
            for chunk in chunk_text_for_stream(answer):
                yield "answer.chunk", {
                    "run_id": run_id,
                    "session_id": None if session_id is None else str(session_id),
                    "content": chunk,
                }
            yield "answer.completed", self._build_answer_completed_payload(
                run_id=run_id,
                session_id=session_id,
                result=result,
            )
            return result

        return None

    def _run_grounded_tool_batch(
        self,
        *,
        batch: list[tuple[int, Any, str]],
        actor: CurrentActor,
        request_id: str,
        message: str,
        retrieval_query: str | None,
        search_languages: Sequence[str],
        lexical_enabled: bool,
        citation_index_by_document_id: dict[UUID, int],
        collected_hits: list[RetrievalSearchHit],
        run_id: str,
        session_id: UUID | None,
        transcript: list[ProviderTranscriptMessage],
        tool_call_records: list[ToolCallRecord],
    ) -> Generator[tuple[str, dict[str, object]], None, int]:
        tool_registry = self.tool_registry
        if tool_registry is None:
            raise ValueError("Grounded tool execution requires an initialized tool registry.")
        started_records: dict[int, ToolCallRecord] = {}
        invocations: list[tuple[int, Any, dict[str, object], str]] = []
        for index, tool_call, phase in batch:
            tool_registry.get_tool_by_name(tool_call.name)
            connector_type = tool_registry.get_tool_connector_type(tool_call.name)
            if connector_type is None:
                raise ValueError(f"Tool {tool_call.name} is missing connector ownership.")
            started_record = self._start_tool_call(
                phase=phase,
                tool_name=tool_call.name,
                connector_type=connector_type,
                tool_kind=tool_registry.get_tool_kind(tool_call.name),
                arguments=tool_call.arguments,
                llm_initiated=True,
                document_id=tool_call.arguments.get("document_id")
                if isinstance(tool_call.arguments.get("document_id"), str)
                else None,
            )
            started_records[index] = started_record
            yield "tool.call.started", self._build_tool_event_payload(
                run_id=run_id,
                session_id=session_id,
                record=started_record,
            )
            invocations.append(
                (
                    index,
                    tool_call,
                    self._augment_tool_arguments(
                        arguments=tool_call.arguments,
                        tool_name=tool_call.name,
                        search_languages=search_languages,
                        lexical_enabled=lexical_enabled,
                        citation_index_by_document_id=citation_index_by_document_id,
                        session_id=session_id,
                    ),
                    self._resolve_tool_query(
                        phase=phase,
                        tool_arguments=tool_call.arguments,
                        message=message,
                        retrieval_query=retrieval_query,
                    ),
                )
            )

        outcomes: dict[int, tuple[str, Any]] = {}
        if len(invocations) == 1:
            index, tool_call, arguments, query = invocations[0]
            outcome = self._execute_grounded_tool_call(
                tool_name=tool_call.name,
                actor=actor,
                request_id=request_id,
                query=query,
                arguments=arguments,
            )
            outcomes[index] = outcome
            yield from self._emit_grounded_tool_completion_event(
                outcome=outcome,
                record=started_records[index],
                run_id=run_id,
                session_id=session_id,
            )
        else:
            with ThreadPoolExecutor(max_workers=len(invocations)) as executor:
                future_to_index = {
                    executor.submit(
                        self._execute_grounded_tool_call,
                        tool_name=tool_call.name,
                        actor=actor,
                        request_id=request_id,
                        query=query,
                        arguments=arguments,
                    ): index
                    for index, tool_call, arguments, query in invocations
                }
                for future in as_completed(future_to_index):
                    index = future_to_index[future]
                    outcome = future.result()
                    outcomes[index] = outcome
                    yield from self._emit_grounded_tool_completion_event(
                        outcome=outcome,
                        record=started_records[index],
                        run_id=run_id,
                        session_id=session_id,
                    )

        live_reads = 0
        for index, tool_call, _arguments, _query in invocations:
            outcome_type, outcome_value = outcomes[index]
            if outcome_type == "success":
                execution_result = outcome_value
                live_context_count = len(execution_result.live_contexts)
                if live_context_count == 0 and execution_result.live_context is not None:
                    live_context_count = 1
                live_reads += live_context_count
                completed_record = started_records[index]
                tool_call_records.append(completed_record)
                transcript.append(
                    ProviderTranscriptMessage(
                        role="tool",
                        content=self._format_grounded_tool_result(
                            execution_result=execution_result,
                            collected_hits=collected_hits,
                            citation_index_by_document_id=citation_index_by_document_id,
                        ),
                        tool_call_id=tool_call.id,
                    )
                )
                continue

            failed_record = started_records[index]
            tool_call_records.append(failed_record)
            transcript.append(
                ProviderTranscriptMessage(
                    role="tool",
                    content=f"Tool failed: {outcome_value}",
                    tool_call_id=tool_call.id,
                )
            )
        return live_reads

    def _emit_grounded_tool_completion_event(
        self,
        *,
        outcome: tuple[str, Any],
        record: ToolCallRecord,
        run_id: str,
        session_id: UUID | None,
    ) -> Generator[tuple[str, dict[str, object]], None, None]:
        outcome_type, outcome_value = outcome
        if outcome_type == "success":
            execution_result = outcome_value
            self._complete_tool_call(
                record,
                result=self._serialize_tool_execution_result(execution_result),
                result_summary=execution_result.result_summary,
                approval_id=execution_result.approval_id,
                approval_status=execution_result.approval_status,
                search_results=execution_result.search_results,
                document_id=None if execution_result.document_id is None else str(execution_result.document_id),
                title=execution_result.title,
                source_url=execution_result.source_url,
            )
            yield "tool.call.completed", self._build_tool_event_payload(
                run_id=run_id,
                session_id=session_id,
                record=record,
            )
            return

        self._fail_tool_call(record, error=outcome_value)
        yield "tool.call.failed", self._build_tool_event_payload(
            run_id=run_id,
            session_id=session_id,
            record=record,
        )

    def _execute_grounded_tool_call(
        self,
        *,
        tool_name: str,
        actor: CurrentActor,
        request_id: str,
        query: str,
        arguments: dict[str, object],
    ) -> tuple[str, Any]:
        tool_registry = self.tool_registry
        if tool_registry is None:
            raise ValueError("Grounded tool execution requires an initialized tool registry.")
        tool, session = tool_registry.build_isolated_tool_by_name(tool_name)
        try:
            execution_result = tool.execute(
                actor=actor,
                request_id=request_id,
                query=query,
                arguments=arguments,
            )
            if session is not None:
                session.commit()
            return "success", execution_result
        except Exception as exc:
            if session is not None:
                session.rollback()
            return "failed", str(exc)
        finally:
            if session is not None:
                session.close()

    @staticmethod
    def _build_grounded_tool_loop_system_prompt(
        *,
        connector_types: Sequence[ConnectorType],
        search_languages: Sequence[str],
    ) -> str:
        return "\n\n".join(
            [
                build_grounded_system_prompt(
                    connector_types=connector_types,
                    search_languages=search_languages,
                ),
                "Grounded tool loop:",
                "- Never ask the user for permission to search more or open more documents — complete the task autonomously using as many tool calls as needed.",
                "- If a question requires data from multiple documents or time periods, gather all of it in consecutive tool calls before giving a final answer.",
                "- Search the authorized index before opening documents unless you already have a document_id from an earlier tool result.",
                "- If a search returns few or low-quality results, issue a follow-up search with a broader or rephrased query before concluding there is no evidence.",
                "- Prefer short keyword queries for broad recall; use specific phrases only when the question demands precision.",
                "- Open a document when its snippet is insufficient to answer reliably.",
                "- Stop searching when you have clearly sufficient evidence or two consecutive searches return substantially overlapping results.",
                "- Answer only from tool results returned in this conversation.",
                "- Cite sources using the citation numbers the search tool assigned in its result — do not renumber them.",
                "- Never invent a citation number.",
            ]
        )

    @staticmethod
    def _build_grounded_tool_loop_user_prompt(
        *,
        message: str,
        retrieval_query: str | None,
        search_languages: Sequence[str],
    ) -> str:
        sections: list[str] = []
        if search_languages:
            sections.append("Search in all of these languages: " + ", ".join(search_languages))
        sections.append(f"Question: {message}")
        normalized_retrieval_query = (retrieval_query or "").strip()
        if normalized_retrieval_query and normalized_retrieval_query != message.strip():
            sections.extend(
                [
                    "",
                    "Contextual retrieval query to preserve follow-up intent:",
                    normalized_retrieval_query,
                ]
            )
        return "\n".join(sections)

    @staticmethod
    def _build_grounded_tool_loop_transcript(
        *,
        system_prompt: str,
        conversation_history: Sequence[ChatConversationTurn],
        initial_user_prompt: str,
    ) -> list[ProviderTranscriptMessage]:
        transcript: list[ProviderTranscriptMessage] = [ProviderTranscriptMessage(role="developer", content=system_prompt)]
        for turn in conversation_history:
            content = turn.content.strip()
            if not content:
                continue
            if turn.role == "assistant":
                transcript.append(ProviderTranscriptMessage(role="assistant", content=content))
                continue
            transcript.append(ProviderTranscriptMessage(role="user", content=content))
        transcript.append(ProviderTranscriptMessage(role="user", content=initial_user_prompt))
        return transcript

    @staticmethod
    def _resolve_tool_query(
        *,
        phase: str,
        tool_arguments: dict[str, object],
        message: str,
        retrieval_query: str | None,
    ) -> str:
        raw_query = tool_arguments.get("query")
        if isinstance(raw_query, str) and raw_query.strip():
            return raw_query
        normalized_retrieval_query = (retrieval_query or "").strip()
        if phase == "search" and normalized_retrieval_query:
            return normalized_retrieval_query
        return message

    def _build_grounded_tool_definitions(
        self,
        *,
        connector_types: Sequence[ConnectorType],
    ) -> tuple[ProviderToolDefinition, ...]:
        tool_registry = self.tool_registry
        if tool_registry is None:
            return ()
        return tuple(
            ProviderToolDefinition(
                name=tool_definition["name"],
                description=tool_definition["description"],
                parameters=tool_definition["parameters"],
            )
            for tool_definition in tool_registry.build_tool_definitions(
                connector_types=connector_types,
            )
        )

    def _augment_tool_arguments(
        self,
        *,
        arguments: dict[str, object],
        tool_name: str,
        search_languages: Sequence[str],
        lexical_enabled: bool,
        citation_index_by_document_id: dict[UUID, int],
        session_id: UUID | None,
    ) -> dict[str, object]:
        resolved = dict(arguments)
        if "query" in resolved:
            resolved.setdefault("search_languages", list(search_languages))
            resolved["lexical_enabled"] = lexical_enabled
            resolved.setdefault("limit", 8)
        tool_registry = self.tool_registry
        if tool_registry is not None and tool_registry.get_tool_kind(tool_name) == "write":
            resolved["session_id"] = "" if session_id is None else str(session_id)
        document_id_values: list[str] = []
        if "document_id" in resolved and isinstance(resolved["document_id"], str):
            document_id_values.append(resolved["document_id"])
        if document_id_values:
            citation_indices: list[int] = []
            for document_id in document_id_values:
                try:
                    citation_indices.append(citation_index_by_document_id.get(UUID(str(document_id)), 1))
                except ValueError:
                    citation_indices.append(1)
            resolved["citation_index"] = min(citation_indices) if citation_indices else 1
        return resolved

    @staticmethod
    def _format_grounded_tool_result(
        *,
        execution_result,
        collected_hits: list[RetrievalSearchHit],
        citation_index_by_document_id: dict[UUID, int],
    ) -> str:
        if execution_result.citations:
            lines = [execution_result.result_summary or "Authorized search results:"]
            for hit in execution_result.citations:
                citation_index = citation_index_by_document_id.get(hit.document_id)
                if citation_index is None:
                    collected_hits.append(hit)
                    citation_index = len(collected_hits)
                    citation_index_by_document_id[hit.document_id] = citation_index
                lines.append(
                    f"[{citation_index}] title={hit.title}; document_id={hit.document_id}; score={hit.score}; snippet={hit.snippet}"
                )
            lines.append("Use these citation numbers when citing sources.")
            return "\n".join(lines)
        live_contexts = execution_result.live_contexts or (
            (execution_result.live_context,) if execution_result.live_context is not None else ()
        )
        if live_contexts:
            lines = [execution_result.result_summary or "Opened authorized source."]
            for live_context in live_contexts:
                citation_labels = ", ".join(f"[{index}]" for index in live_context.citation_indices) or "[1]"
                lines.extend(
                    [
                        f"cited_sources={citation_labels}",
                        f"title={live_context.title}",
                        "content:",
                        live_context.content,
                    ]
                )
            return "\n".join(lines)
        return execution_result.result_summary or "Tool completed."

    @staticmethod
    def _sanitize_provider_answer(answer: str, *, citation_count: int) -> str:
        """Strip citation references that are outside the valid range [1, citation_count]."""
        def _replace(m: re.Match) -> str:
            idx = int(m.group(1))
            return m.group(0) if 1 <= idx <= citation_count else ""
        return re.sub(r"\[(\d+)\]", _replace, answer)

    @staticmethod
    def _start_tool_call(
        *,
        phase: str,
        tool_name: str,
        connector_type: ConnectorType,
        tool_kind: str | None,
        arguments: dict[str, object],
        llm_initiated: bool = False,
        document_id: str | None = None,
        title: str | None = None,
        source_url: str | None = None,
    ) -> ToolCallRecord:
        plugin_metadata = get_plugin_registry().get_by_connector_type(connector_type).metadata
        return ToolCallRecord(
            id=f"{phase}:{tool_name}:{utcnow().timestamp()}",
            phase=phase,
            tool_name=tool_name,
            connector_type=connector_type,
            tool_kind=tool_kind,
            plugin_id=plugin_metadata.plugin_id,
            plugin_label=plugin_metadata.label,
            status="started",
            llm_initiated=llm_initiated,
            arguments=arguments,
            document_id=document_id,
            title=title,
            source_url=source_url,
            started_at=utcnow(),
        )

    @staticmethod
    def _complete_tool_call(
        record: ToolCallRecord,
        *,
        result: dict[str, object] | None = None,
        result_summary: str | None,
        approval_id: str | None = None,
        approval_status: str | None = None,
        search_results: tuple[dict[str, object], ...] = (),
        document_id: str | None = None,
        title: str | None = None,
        source_url: str | None = None,
    ) -> ToolCallRecord:
        record.status = "completed"
        record.result = result
        record.result_summary = result_summary
        record.approval_id = approval_id
        record.approval_status = approval_status
        record.search_results = search_results
        record.completed_at = utcnow()
        if document_id:
            record.document_id = document_id
        if title:
            record.title = title
        if source_url:
            record.source_url = source_url
        return record

    @staticmethod
    def _fail_tool_call(record: ToolCallRecord, *, error: str) -> ToolCallRecord:
        record.status = "failed"
        record.error = error
        record.completed_at = utcnow()
        return record

    @staticmethod
    def _build_tool_event_payload(
        *,
        run_id: str,
        session_id: UUID | None,
        record: ToolCallRecord,
    ) -> dict[str, object]:
        return {
            "run_id": run_id,
            "session_id": None if session_id is None else str(session_id),
            **record.to_dict(),
        }

    @staticmethod
    def _serialize_tool_execution_result(execution_result) -> dict[str, object]:
        payload: dict[str, object] = {}
        if execution_result.result_summary is not None:
            payload["result_summary"] = execution_result.result_summary
        if execution_result.document_id is not None:
            payload["document_id"] = str(execution_result.document_id)
        if execution_result.title is not None:
            payload["title"] = execution_result.title
        if execution_result.source_url is not None:
            payload["source_url"] = execution_result.source_url
        if execution_result.approval_id is not None:
            payload["approval_id"] = execution_result.approval_id
        if execution_result.approval_status is not None:
            payload["approval_status"] = execution_result.approval_status
        if execution_result.search_results:
            payload["search_results"] = [dict(result) for result in execution_result.search_results]
        if execution_result.display_payload:
            payload["display_payload"] = dict(execution_result.display_payload)
        if execution_result.citations:
            payload["citations"] = [
                {
                    "document_id": str(hit.document_id),
                    "chunk_id": str(hit.chunk_id),
                    "connector_type": hit.connector_type,
                    "title": hit.title,
                    "source_url": hit.source_url,
                    "citation_text": hit.citation_text,
                    "path": hit.path,
                    "snippet": hit.snippet,
                    "score": hit.score,
                }
                for hit in execution_result.citations
            ]
        if execution_result.live_context is not None:
            payload["live_context"] = {
                "tool_name": execution_result.live_context.tool_name,
                "connector_type": execution_result.live_context.connector_type,
                "title": execution_result.live_context.title,
                "source_url": execution_result.live_context.source_url,
                "content": execution_result.live_context.content,
                "citation_indices": list(execution_result.live_context.citation_indices),
            }
        if execution_result.live_contexts:
            payload["live_contexts"] = [
                {
                    "tool_name": live_context.tool_name,
                    "connector_type": live_context.connector_type,
                    "title": live_context.title,
                    "source_url": live_context.source_url,
                    "content": live_context.content,
                    "citation_indices": list(live_context.citation_indices),
                }
                for live_context in execution_result.live_contexts
            ]
        if execution_result.debug_payload:
            payload["debug_payload"] = dict(execution_result.debug_payload)
        return payload

    @staticmethod
    def _build_tool_call_debug_record(record: ToolCallRecord) -> dict[str, object]:
        duration_ms: int | None = None
        if record.started_at is not None and record.completed_at is not None:
            duration_ms = max(
                0,
                int((record.completed_at - record.started_at).total_seconds() * 1000),
            )
        return {
            "id": record.id,
            "phase": record.phase,
            "tool_name": record.tool_name,
            "connector_type": record.connector_type,
            "tool_kind": record.tool_kind,
            "plugin_id": record.plugin_id,
            "plugin_label": record.plugin_label,
            "status": record.status,
            "llm_initiated": record.llm_initiated,
            "arguments": dict(record.arguments),
            "result": None if record.result is None else dict(record.result),
            "result_summary": record.result_summary,
            "started_at": None if record.started_at is None else record.started_at.isoformat(),
            "completed_at": None if record.completed_at is None else record.completed_at.isoformat(),
            "duration_ms": duration_ms,
            "error": record.error,
        }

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
