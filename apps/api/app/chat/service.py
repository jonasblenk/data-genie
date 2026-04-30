from __future__ import annotations

import base64
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.admin_settings.service import AdminSettingsService
from app.auth.service import CurrentActor, ensure_actor_persisted
from app.chat.helpers import (
    build_conversation_history_turns,
    build_contextual_retrieval_query,
    dedupe_serialized_chat_citations,
    derive_latest_user_message_from_messages,
    encode_pseudo_id,
    normalize_chat_mode,
    normalize_chat_session_title,
    should_auto_update_chat_session_title,
    sort_chat_messages_for_display,
)
from app.chat.providers import ChatProvider, LiveDocumentContext, build_chat_provider_from_configuration
from app.chat.orchestrator import ChatOrchestrator
from app.chat.schemas import (
    ChatQueryResponse,
    ChatSessionDetailRecord,
    ChatSessionMessageRecord,
    ChatSessionPageRecord,
    ChatSessionRecord,
    ChatSettingsRecord,
)
from app.chat.tool_registry import ChatToolRegistry, build_chat_tool_registry
from app.config import get_settings
from data_genie_plugin_base import ConnectorType
from app.db.models import (
    ActionApproval,
    AuditActorType,
    AuditEvent,
    AuditSeverity,
    ChatMessage,
    ChatRole,
    ChatSession,
)
from app.retrieval.service import RetrievalSearchHit, RetrievalService

MAX_LIVE_DOCUMENT_TOOL_READS = 20


@dataclass(slots=True)
class ChatService:
    session: Session
    provider: ChatProvider
    tool_registry: ChatToolRegistry | None = None
    iterative_search_enabled: bool = False

    def list_sessions(
        self,
        *,
        actor: CurrentActor,
        limit: int = 20,
        cursor: str | None = None,
    ) -> ChatSessionPageRecord:
        persisted_actor = ensure_actor_persisted(self.session, actor)
        query = (
            select(ChatSession)
            .where(ChatSession.user_id == persisted_actor.user_id)
            .order_by(ChatSession.updated_at.desc(), ChatSession.created_at.desc(), ChatSession.id.desc())
        )
        if cursor:
            updated_at, created_at, session_id = self._decode_session_cursor(cursor)
            query = query.where(
                or_(
                    ChatSession.updated_at < updated_at,
                    and_(
                        ChatSession.updated_at == updated_at,
                        ChatSession.created_at < created_at,
                    ),
                    and_(
                        ChatSession.updated_at == updated_at,
                        ChatSession.created_at == created_at,
                        ChatSession.id < session_id,
                    ),
                )
            )
        session_models = self.session.execute(query.limit(limit + 1)).scalars().all()
        has_more = len(session_models) > limit
        page_models = session_models[:limit]
        approval_by_session_id = self._list_latest_approval_ids(page_models)
        messages_by_session_id = self._list_messages_by_session_id(page_models)
        items = [
            self._serialize_session(
                model,
                approval_by_session_id.get(model.id),
                messages_by_session_id.get(model.id, []),
            )
            for model in page_models
        ]
        next_cursor = self._encode_session_cursor(page_models[-1]) if has_more and page_models else None
        return ChatSessionPageRecord.model_validate({
            "items": items,
            "next_cursor": next_cursor,
            "has_more": has_more,
        })

    def get_chat_settings(self) -> ChatSettingsRecord:
        return ChatSettingsRecord.model_validate(AdminSettingsService(self.session).get_chat_settings_summary())

    def get_session_detail(self, *, session_id: UUID, actor: CurrentActor) -> ChatSessionDetailRecord:
        session_model, _persisted_actor = self._get_owned_session(session_id=session_id, actor=actor)
        approval_id = self._list_latest_approval_ids([session_model]).get(session_model.id)
        messages = self._list_messages_by_session_id([session_model]).get(session_model.id, [])
        return ChatSessionDetailRecord.model_validate({
            **self._serialize_session(session_model, approval_id, messages),
            "messages": [self._serialize_message(message) for message in messages],
        })

    def create_session(
        self,
        *,
        actor: CurrentActor,
        pseudo_id: str | None = None,
        message: str = "",
        chat_mode: str = "grounded",
        connector_types: Sequence[ConnectorType] = (),
        model_key: str | None = None,
    ) -> ChatSessionRecord:
        persisted_actor = ensure_actor_persisted(self.session, actor)
        persisted_user_id = _require_actor_user_id(persisted_actor)
        runtime = AdminSettingsService(self.session).resolve_chat_runtime_configuration(
            model_key=model_key,
            actor=persisted_actor,
        )
        session_model = ChatSession(
            user_id=persisted_user_id,
            pseudo_id=self._allocate_pseudo_id(user_id=persisted_user_id, requested_pseudo_id=pseudo_id),
            title=None,
            chat_mode=normalize_chat_mode(chat_mode),
            connector_types_json=list(connector_types),
            selected_model_key=runtime.key,
            provider=runtime.configuration.provider or "preview",
            model=runtime.configuration.model or "preview",
        )
        self.session.add(session_model)
        self.session.commit()
        self.session.refresh(session_model)
        return ChatSessionRecord.model_validate(self._serialize_session(session_model))

    def update_session(
        self,
        *,
        session_id: UUID,
        actor: CurrentActor,
        title: str | None = None,
        chat_mode: str | None = None,
        connector_types: Sequence[ConnectorType] | None = None,
        model_key: str | None = None,
    ) -> ChatSessionRecord:
        session_model, persisted_actor = self._get_owned_session(session_id=session_id, actor=actor)
        if title is not None:
            session_model.title = normalize_chat_session_title(title)
        if chat_mode is not None:
            session_model.chat_mode = normalize_chat_mode(chat_mode)
        if connector_types is not None:
            session_model.connector_types_json = list(connector_types)
        if model_key is not None:
            runtime = AdminSettingsService(self.session).resolve_chat_runtime_configuration(
                model_key=model_key,
                actor=persisted_actor,
            )
            session_model.selected_model_key = runtime.key
            session_model.provider = runtime.configuration.provider or session_model.provider
            session_model.model = runtime.configuration.model or session_model.model
        self.session.commit()
        self.session.refresh(session_model)
        approval_id = self._list_latest_approval_ids([session_model]).get(session_model.id)
        return ChatSessionRecord.model_validate(self._serialize_session(session_model, approval_id))

    def delete_session(self, *, session_id: UUID, actor: CurrentActor) -> None:
        session_model, _persisted_actor = self._get_owned_session(session_id=session_id, actor=actor)
        self.session.delete(session_model)
        self.session.commit()

    def answer_question(
        self,
        *,
        session_id: UUID | None = None,
        message: str,
        chat_mode: str,
        connector_types: Sequence[ConnectorType],
        search_languages: Sequence[str] = (),
        lexical_enabled: bool = False,
        web_search_enabled: bool = False,
        max_citations: int,
        model_key: str | None = None,
        actor: CurrentActor,
        request_id: str,
    ) -> ChatQueryResponse:
        normalized_message = message.strip()
        normalized_chat_mode = normalize_chat_mode(chat_mode)
        session_model = self._resolve_session_for_query(
            session_id=session_id,
            actor=actor,
            normalized_message=normalized_message,
            normalized_chat_mode=normalized_chat_mode,
            connector_types=connector_types,
        )
        existing_messages: list[ChatMessage] = []
        if session_model is not None:
            existing_messages = self._list_messages_by_session_id([session_model]).get(session_model.id, [])
        conversation_history = build_conversation_history_turns(existing_messages)
        retrieval_query = build_contextual_retrieval_query(
            message=normalized_message,
            messages=existing_messages,
        )
        persisted_actor = ensure_actor_persisted(self.session, actor)
        requested_model_key = model_key or (None if session_model is None else session_model.selected_model_key)
        chat_settings = AdminSettingsService(self.session).get_chat_settings_summary()
        if requested_model_key is None and chat_settings["default_model_key"] is None:
            resolved_runtime = None
            provider = self.provider
        else:
            resolved_runtime = AdminSettingsService(self.session).resolve_chat_runtime_configuration(
                model_key=requested_model_key,
                actor=persisted_actor,
            )
            provider = build_chat_provider_from_configuration(resolved_runtime.configuration)
        result = self._run_orchestration(
            session_model=session_model,
            existing_messages=existing_messages,
            conversation_history=conversation_history,
            normalized_message=normalized_message,
            retrieval_query=retrieval_query,
            normalized_chat_mode=normalized_chat_mode,
            connector_types=connector_types,
            search_languages=search_languages,
            lexical_enabled=lexical_enabled,
            web_search_enabled=web_search_enabled,
            max_citations=max_citations,
            provider=provider,
            actor=persisted_actor,
            request_id=request_id,
        )
        self._persist_chat_result(
            session_model=session_model,
            existing_messages=existing_messages,
            conversation_history=conversation_history,
            normalized_message=normalized_message,
            normalized_chat_mode=normalized_chat_mode,
            connector_types=connector_types,
            search_languages=search_languages,
            lexical_enabled=lexical_enabled,
            web_search_enabled=web_search_enabled,
            retrieval_query=retrieval_query,
            actor=persisted_actor,
            request_id=request_id,
            result=result,
            selected_model_key=None if resolved_runtime is None else resolved_runtime.key,
        )
        return ChatQueryResponse.model_validate(self._build_chat_response_payload(
            session_model=session_model,
            result=result,
            selected_model_key=None if resolved_runtime is None else resolved_runtime.key,
        ))

    def stream_answer_question(
        self,
        *,
        session_id: UUID | None = None,
        message: str,
        chat_mode: str,
        connector_types: Sequence[ConnectorType],
        search_languages: Sequence[str] = (),
        lexical_enabled: bool = False,
        web_search_enabled: bool = False,
        max_citations: int,
        model_key: str | None = None,
        actor: CurrentActor,
        request_id: str,
    ):
        normalized_message = message.strip()
        normalized_chat_mode = normalize_chat_mode(chat_mode)
        session_model = self._resolve_session_for_query(
            session_id=session_id,
            actor=actor,
            normalized_message=normalized_message,
            normalized_chat_mode=normalized_chat_mode,
            connector_types=connector_types,
        )
        existing_messages: list[ChatMessage] = []
        if session_model is not None:
            existing_messages = self._list_messages_by_session_id([session_model]).get(session_model.id, [])
        conversation_history = build_conversation_history_turns(existing_messages)
        retrieval_query = build_contextual_retrieval_query(
            message=normalized_message,
            messages=existing_messages,
        )
        persisted_actor = ensure_actor_persisted(self.session, actor)
        requested_model_key = model_key or (None if session_model is None else session_model.selected_model_key)
        chat_settings = AdminSettingsService(self.session).get_chat_settings_summary()
        if requested_model_key is None and chat_settings["default_model_key"] is None:
            resolved_runtime = None
            provider = self.provider
        else:
            resolved_runtime = AdminSettingsService(self.session).resolve_chat_runtime_configuration(
                model_key=requested_model_key,
                actor=persisted_actor,
            )
            provider = build_chat_provider_from_configuration(resolved_runtime.configuration)

        def generator():
            try:
                orchestrator = ChatOrchestrator(
                    provider=provider,
                    tool_registry=None if normalized_chat_mode == "general" else self._get_tool_registry(),
                    iterative_search_enabled=self.iterative_search_enabled,
                )
                stream = orchestrator.run_stream(
                    message=normalized_message,
                    retrieval_query=retrieval_query,
                    chat_mode=normalized_chat_mode,
                    connector_types=connector_types,
                    search_languages=search_languages,
                    lexical_enabled=lexical_enabled,
                    web_search_enabled=web_search_enabled,
                    max_citations=max_citations,
                    actor=persisted_actor,
                    request_id=request_id,
                    session_id=None if session_model is None else session_model.id,
                    conversation_history=conversation_history,
                )
                result = None
                while True:
                    try:
                        event_name, payload = next(stream)
                        yield event_name, payload
                    except StopIteration as stop:
                        result = stop.value
                        break

                if result is None:
                    return

                assistant_message = self._persist_chat_result(
                    session_model=session_model,
                    existing_messages=existing_messages,
                    conversation_history=conversation_history,
                    normalized_message=normalized_message,
                    normalized_chat_mode=normalized_chat_mode,
                    connector_types=connector_types,
                    search_languages=search_languages,
                    lexical_enabled=lexical_enabled,
                    web_search_enabled=web_search_enabled,
                    retrieval_query=retrieval_query,
                    actor=persisted_actor,
                    request_id=request_id,
                    result=result,
                    selected_model_key=None if resolved_runtime is None else resolved_runtime.key,
                )
                yield "run.completed", {
                    "run_id": request_id,
                    "session_id": None if session_model is None else str(session_model.id),
                    "message_id": None if assistant_message is None else str(assistant_message.id),
                    **self._build_chat_response_payload(
                        session_model=session_model,
                        result=result,
                        selected_model_key=None if resolved_runtime is None else resolved_runtime.key,
                    ),
                }
            except Exception as exc:
                self._persist_chat_failure(
                    session_model=session_model,
                    conversation_history=conversation_history,
                    normalized_message=normalized_message,
                    normalized_chat_mode=normalized_chat_mode,
                    connector_types=connector_types,
                    search_languages=search_languages,
                    lexical_enabled=lexical_enabled,
                    web_search_enabled=web_search_enabled,
                    retrieval_query=retrieval_query,
                    actor=persisted_actor,
                    request_id=request_id,
                    error=str(exc),
                )
                yield "run.failed", {
                    "run_id": request_id,
                    "session_id": None if session_model is None else str(session_model.id),
                    "error": str(exc),
                }

        return generator()

    def _load_live_document_contexts(
        self,
        *,
        hits: Sequence[RetrievalSearchHit],
        actor: CurrentActor,
        request_id: str,
        query: str,
    ) -> tuple[list[LiveDocumentContext], list[dict[str, object]]]:
        tool_registry = self._get_tool_registry()
        if tool_registry is None:
            return [], []

        seen_document_ids: set[UUID] = set()
        live_contexts: list[LiveDocumentContext] = []
        tool_calls: list[dict[str, object]] = []

        for citation_index, hit in enumerate(hits, start=1):
            if len(live_contexts) >= MAX_LIVE_DOCUMENT_TOOL_READS:
                break
            if hit.document_id in seen_document_ids:
                continue

            seen_document_ids.add(hit.document_id)
            try:
                read_tool = tool_registry.get_read_tool(hit.connector_type)
            except ValueError:
                continue
            try:
                read_method = getattr(read_tool, "read_document", None) or getattr(read_tool, "read_issue", None)
                if read_method is None:
                    raise ValueError(f"Read tool {getattr(read_tool, 'name', 'unknown')} does not support live reads.")
                live_context = read_method(
                    document_id=hit.document_id,
                    principal_ids=tuple(actor.principal_ids),
                    actor=actor,
                    request_id=request_id,
                    citation_index=citation_index,
                    query=query,
                )
                live_contexts.append(live_context)
                tool_calls.append(
                    {
                        "tool_name": live_context.tool_name,
                        "connector_type": live_context.connector_type,
                        "document_id": str(hit.document_id),
                        "title": live_context.title,
                        "source_url": live_context.source_url or hit.source_url,
                        "status": "completed",
                    }
                )
            except Exception as exc:
                tool_calls.append(
                    {
                        "tool_name": getattr(read_tool, "name", "plugin_read_document"),
                        "connector_type": hit.connector_type,
                        "document_id": str(hit.document_id),
                        "title": hit.title,
                        "source_url": hit.source_url,
                        "status": "failed",
                        "error": str(exc),
                    }
                )

        return live_contexts, tool_calls

    def _resolve_session_for_query(
        self,
        *,
        session_id: UUID | None,
        actor: CurrentActor,
        normalized_message: str,
        normalized_chat_mode: str,
        connector_types: Sequence[ConnectorType],
    ) -> ChatSession | None:
        if session_id is None:
            return None

        session_model, persisted_actor = self._get_owned_session(session_id=session_id, actor=actor)
        session_model.chat_mode = normalized_chat_mode
        session_model.connector_types_json = list(connector_types)
        session_model.provider = session_model.provider or "preview"
        session_model.model = session_model.model or "preview"
        persisted_user_id = _require_actor_user_id(persisted_actor)
        if session_model.user_id != persisted_user_id:
            session_model.user_id = persisted_user_id
        return session_model

    def _get_owned_session(self, *, session_id: UUID, actor: CurrentActor) -> tuple[ChatSession, CurrentActor]:
        persisted_actor = ensure_actor_persisted(self.session, actor)
        session_model = self.session.execute(
            select(ChatSession).where(
                ChatSession.id == session_id,
                ChatSession.user_id == persisted_actor.user_id,
            )
        ).scalar_one_or_none()
        if session_model is None:
            raise ValueError("Chat session was not found.")
        return session_model, persisted_actor

    def _list_latest_approval_ids(self, session_models: Sequence[ChatSession]) -> dict[UUID, str]:
        session_ids = [session_model.id for session_model in session_models]
        if not session_ids:
            return {}

        approvals = (
            self.session.execute(
                select(ActionApproval)
                .where(ActionApproval.session_id.in_(session_ids))
                .order_by(ActionApproval.created_at.desc())
            )
            .scalars()
            .all()
        )
        latest_by_session_id: dict[UUID, str] = {}
        for approval in approvals:
            if approval.session_id is None or approval.session_id in latest_by_session_id:
                continue
            latest_by_session_id[approval.session_id] = str(approval.id)
        return latest_by_session_id

    def _list_messages_by_session_id(
        self,
        session_models: Sequence[ChatSession],
    ) -> dict[UUID, list[ChatMessage]]:
        session_ids = [session_model.id for session_model in session_models]
        if not session_ids:
            return {}

        messages = (
            self.session.execute(
                select(ChatMessage)
                .where(ChatMessage.session_id.in_(session_ids))
                .order_by(ChatMessage.session_id.asc(), ChatMessage.created_at.asc())
            )
            .scalars()
            .all()
        )
        messages_by_session_id: dict[UUID, list[ChatMessage]] = {session_id: [] for session_id in session_ids}
        for message in messages:
            messages_by_session_id.setdefault(message.session_id, []).append(message)
        for session_id, session_messages in messages_by_session_id.items():
            messages_by_session_id[session_id] = sort_chat_messages_for_display(session_messages)
        return messages_by_session_id

    def _serialize_session(
        self,
        session_model: ChatSession,
        approval_id: str | None = None,
        messages: Sequence[ChatMessage] = (),
    ) -> dict[str, object]:
        latest_user_message = derive_latest_user_message_from_messages(messages)
        return {
            "id": str(session_model.id),
            "pseudo_id": session_model.pseudo_id,
            "title": session_model.title,
            "message": latest_user_message,
            "chat_mode": normalize_chat_mode(session_model.chat_mode),
            "connector_types": list(session_model.connector_types_json or []),
            "selected_model_key": session_model.selected_model_key,
            "approval_id": approval_id,
            "created_at": session_model.created_at,
            "updated_at": session_model.updated_at,
        }

    def _serialize_message(self, message: ChatMessage) -> dict[str, object]:
        citations = dedupe_serialized_chat_citations(message.citations_json)
        return ChatSessionMessageRecord.model_validate({
            "id": str(message.id),
            "role": message.role.value,
            "content": message.content,
            "citations": [
                {
                    "kind": citation.get("kind", "retrieval"),
                    "document_id": citation.get("document_id"),
                    "chunk_id": citation.get("chunk_id"),
                    "connector_type": citation.get("connector_type") or "web",
                    "title": citation.get("title"),
                    "source_url": citation.get("source_url"),
                    "citation_text": citation.get("citation_text"),
                    "path": citation.get("path"),
                    "snippet": citation.get("snippet"),
                    "score": citation.get("score"),
                }
                for citation in citations
            ],
            "tool_calls": [
                {
                    "id": tool_call.get("id"),
                    "phase": tool_call.get("phase"),
                    "tool_name": tool_call.get("tool_name"),
                    "connector_type": tool_call.get("connector_type"),
                    "tool_kind": tool_call.get("tool_kind"),
                    "plugin_id": tool_call.get("plugin_id"),
                    "plugin_label": tool_call.get("plugin_label"),
                    "llm_initiated": bool(tool_call.get("llm_initiated")),
                    "arguments": tool_call.get("arguments") or {},
                    "result": tool_call.get("result"),
                    "result_summary": tool_call.get("result_summary"),
                    "approval_id": tool_call.get("approval_id"),
                    "approval_status": tool_call.get("approval_status"),
                    "document_id": tool_call.get("document_id"),
                    "title": tool_call.get("title"),
                    "source_url": tool_call.get("source_url"),
                    "status": tool_call.get("status"),
                    "started_at": tool_call.get("started_at"),
                    "completed_at": tool_call.get("completed_at"),
                    "error": tool_call.get("error"),
                }
                for tool_call in message.tool_calls_json
            ],
            "generation_provider": message.generation_provider,
            "generation_model": message.generation_model,
            "generation_usage": message.generation_usage_json,
            "response_duration_seconds": message.response_duration_seconds,
            "created_at": message.created_at,
        }).model_dump(mode="python")

    def _encode_session_cursor(self, session_model: ChatSession) -> str:
        payload = json.dumps(
            {
                "updated_at": session_model.updated_at.isoformat(),
                "created_at": session_model.created_at.isoformat(),
                "id": str(session_model.id),
            },
            separators=(",", ":"),
        ).encode("utf-8")
        return base64.urlsafe_b64encode(payload).decode("ascii")

    def _decode_session_cursor(self, cursor: str) -> tuple[datetime, datetime, UUID]:
        try:
            padding = "=" * (-len(cursor) % 4)
            decoded = base64.urlsafe_b64decode(f"{cursor}{padding}")
            payload = json.loads(decoded.decode("utf-8"))
            updated_at = datetime.fromisoformat(payload["updated_at"])
            created_at = datetime.fromisoformat(payload["created_at"])
            session_id = UUID(payload["id"])
        except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
            raise ValueError("Chat session cursor is invalid.") from exc

        return updated_at, created_at, session_id

    def _allocate_pseudo_id(self, *, user_id: UUID, requested_pseudo_id: str | None = None) -> str:
        existing_pseudo_ids = {
            pseudo_id
            for pseudo_id in self.session.execute(
                select(ChatSession.pseudo_id).where(ChatSession.user_id == user_id)
            ).scalars()
        }
        if requested_pseudo_id:
            normalized_requested = requested_pseudo_id.strip().upper()
            if normalized_requested and normalized_requested not in existing_pseudo_ids:
                return normalized_requested

        for index in range(36**2):
            candidate = encode_pseudo_id(index)
            if candidate not in existing_pseudo_ids:
                return candidate
        raise RuntimeError("No chat session pseudo IDs are available.")

    def _run_orchestration(
        self,
        *,
        session_model: ChatSession | None,
        existing_messages: Sequence[ChatMessage],
        conversation_history,
        normalized_message: str,
        retrieval_query: str,
        normalized_chat_mode: str,
        connector_types: Sequence[ConnectorType],
        search_languages: Sequence[str],
        lexical_enabled: bool,
        web_search_enabled: bool,
        max_citations: int,
        provider: ChatProvider,
        actor: CurrentActor,
        request_id: str,
    ):
        orchestrator = ChatOrchestrator(
            provider=provider,
            tool_registry=None if normalized_chat_mode == "general" else self._get_tool_registry(),
            iterative_search_enabled=self.iterative_search_enabled,
        )
        stream = orchestrator.run_stream(
            message=normalized_message,
            retrieval_query=retrieval_query,
            chat_mode=normalized_chat_mode,
            connector_types=connector_types,
            search_languages=search_languages,
            lexical_enabled=lexical_enabled,
            web_search_enabled=web_search_enabled,
            max_citations=max_citations,
            actor=actor,
            request_id=request_id,
            session_id=None if session_model is None else session_model.id,
            conversation_history=conversation_history,
        )
        while True:
            try:
                next(stream)
            except StopIteration as stop:
                return stop.value

    def _persist_chat_result(
        self,
        *,
        session_model: ChatSession | None,
        existing_messages: Sequence[ChatMessage],
        conversation_history: Sequence[object],
        normalized_message: str,
        normalized_chat_mode: str,
        connector_types: Sequence[ConnectorType],
        search_languages: Sequence[str],
        lexical_enabled: bool,
        web_search_enabled: bool,
        retrieval_query: str,
        actor: CurrentActor,
        request_id: str,
        result,
        selected_model_key: str | None,
    ) -> ChatMessage | None:
        assistant_message: ChatMessage | None = None
        if session_model is not None:
            previous_latest_user_message = derive_latest_user_message_from_messages(existing_messages)
            if should_auto_update_chat_session_title(
                current_title=session_model.title,
                previous_latest_user_message=previous_latest_user_message,
            ):
                session_model.title = normalize_chat_session_title(normalized_message)
            session_model.chat_mode = normalized_chat_mode
            session_model.connector_types_json = list(connector_types)
            session_model.selected_model_key = selected_model_key
            session_model.provider = result.generation_provider or session_model.provider or "preview"
            session_model.model = result.generation_model or session_model.model or "preview"
            user_message_created_at = datetime.now(UTC)
            self.session.add(
                ChatMessage(
                    session_id=session_model.id,
                    role=ChatRole.USER,
                    content=normalized_message,
                    created_at=user_message_created_at,
                )
            )
            assistant_message = ChatMessage(
                session_id=session_model.id,
                role=ChatRole.ASSISTANT,
                content=result.answer,
                created_at=user_message_created_at + timedelta(microseconds=1),
                citations_json=[
                    citation.to_dict()
                    for citation in result.citations
                ],
                tool_calls_json=list(result.tool_calls),
                generation_provider=result.generation_provider,
                generation_model=result.generation_model,
                generation_usage_json=result.generation_usage,
                response_duration_seconds=result.response_duration_seconds,
            )
            self.session.add(assistant_message)

        self.session.add(
            AuditEvent(
                event_name="chat.run.completed",
                actor_type=AuditActorType.USER,
                actor_id=actor.email,
                severity=AuditSeverity.INFO,
                request_id=request_id,
                target_type="chat.preview",
                target_id=request_id,
                metadata_json={
                    "message": normalized_message,
                    "retrieval_query": retrieval_query if normalized_chat_mode == "grounded" else None,
                    "session_id": None if session_model is None else str(session_model.id),
                    "chat_mode": normalized_chat_mode,
                    "connector_types": [connector_type for connector_type in connector_types],
                    "search_languages": list(search_languages),
                    "lexical_enabled": lexical_enabled,
                    "web_search_enabled": web_search_enabled,
                    "conversation_history_turn_count": len(conversation_history),
                    "citation_count": len(result.citations),
                    "answer_mode": result.answer_mode,
                    "generation_provider": result.generation_provider,
                    "generation_model": result.generation_model,
                    "generation_usage": result.generation_usage,
                    "generation_error": result.generation_error,
                    "response_duration_seconds": result.response_duration_seconds,
                    "tool_call_count": len(result.tool_calls),
                    "tool_calls": list(result.tool_calls),
                    "citations": [
                        {
                            "kind": citation.kind,
                            "document_id": citation.document_id,
                            "chunk_id": citation.chunk_id,
                        }
                        for citation in result.citations
                    ],
                },
            )
        )
        self.session.commit()
        if assistant_message is not None:
            self.session.refresh(assistant_message)
        return assistant_message

    def _persist_chat_failure(
        self,
        *,
        session_model: ChatSession | None,
        conversation_history: Sequence[object],
        normalized_message: str,
        normalized_chat_mode: str,
        connector_types: Sequence[ConnectorType],
        search_languages: Sequence[str],
        lexical_enabled: bool,
        web_search_enabled: bool,
        retrieval_query: str,
        actor: CurrentActor,
        request_id: str,
        error: str,
    ) -> None:
        self.session.add(
            AuditEvent(
                event_name="chat.run.failed",
                actor_type=AuditActorType.USER,
                actor_id=actor.email,
                severity=AuditSeverity.ERROR,
                request_id=request_id,
                target_type="chat.preview",
                target_id=request_id,
                metadata_json={
                    "message": normalized_message,
                    "retrieval_query": retrieval_query if normalized_chat_mode == "grounded" else None,
                    "session_id": None if session_model is None else str(session_model.id),
                    "chat_mode": normalized_chat_mode,
                    "connector_types": [connector_type for connector_type in connector_types],
                    "search_languages": list(search_languages),
                    "lexical_enabled": lexical_enabled,
                    "web_search_enabled": web_search_enabled,
                    "conversation_history_turn_count": len(conversation_history),
                    "error": error,
                },
            )
        )
        self.session.commit()

    @staticmethod
    def _build_chat_response_payload(
        *,
        session_model: ChatSession | None,
        result,
        selected_model_key: str | None,
    ) -> dict[str, object]:
        return {
            "session_id": None if session_model is None else str(session_model.id),
            "selected_model_key": selected_model_key,
            "message": result.message,
            "answer": result.answer,
            "answer_mode": result.answer_mode,
            "generation_provider": result.generation_provider,
            "generation_model": result.generation_model,
            "generation_usage": result.generation_usage,
            "generation_error": result.generation_error,
            "llm_debug": result.llm_debug,
            "response_duration_seconds": result.response_duration_seconds,
            "citations": [citation.to_dict() for citation in result.citations],
            "tool_calls": list(result.tool_calls),
        }

    def _get_tool_registry(self) -> ChatToolRegistry:
        if self.tool_registry is not None:
            return self.tool_registry
        return build_chat_tool_registry(self.session)


def get_chat_service(session: Session) -> ChatService:
    configuration = AdminSettingsService(session).get_effective_chat_configuration()
    tool_registry = build_chat_tool_registry(session)
    return ChatService(
        session=session,
        provider=build_chat_provider_from_configuration(configuration),
        tool_registry=tool_registry,
        iterative_search_enabled=get_settings().chat_iterative_search_enabled,
    )


def _require_actor_user_id(actor: CurrentActor) -> UUID:
    if actor.user_id is None:
        raise ValueError("Persisted actor is missing a user ID.")
    return actor.user_id
