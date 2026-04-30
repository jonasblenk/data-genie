from __future__ import annotations

from collections.abc import Iterator
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse

from app.api.dependencies import chat_service_dependency
from app.auth.service import CurrentActor, require_persisted_current_actor
from app.chat.schemas import (
    ChatSettingsRecord,
    ChatQueryRequest,
    ChatQueryResponse,
    ChatSessionCreateRequest,
    ChatSessionDetailRecord,
    ChatSessionPageRecord,
    ChatSessionRecord,
    ChatSessionUpdateRequest,
)
from app.chat.service import ChatService
from app.chat.streaming import format_sse_event

router = APIRouter()


@router.post("/query", response_model=ChatQueryResponse)
def query_chat_preview(
    payload: ChatQueryRequest,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_current_actor),
    service: ChatService = Depends(chat_service_dependency),
) -> ChatQueryResponse:
    try:
        response = service.answer_question(
            session_id=UUID(payload.session_id) if payload.session_id else None,
            message=payload.message,
            chat_mode=payload.chat_mode,
            connector_types=payload.connector_types,
            search_languages=payload.search_languages,
            lexical_enabled=payload.lexical_enabled,
            web_search_enabled=payload.web_search_enabled,
            max_citations=payload.max_citations,
            model_key=payload.model_key,
            actor=actor,
            request_id=request.state.request_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return response


@router.post("/query-stream")
def query_chat_preview_stream(
    payload: ChatQueryRequest,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_current_actor),
    service: ChatService = Depends(chat_service_dependency),
) -> StreamingResponse:
    def event_stream() -> Iterator[str]:
        try:
            for event_name, event_payload in service.stream_answer_question(
                session_id=UUID(payload.session_id) if payload.session_id else None,
                message=payload.message,
                chat_mode=payload.chat_mode,
                connector_types=payload.connector_types,
                search_languages=payload.search_languages,
                lexical_enabled=payload.lexical_enabled,
                web_search_enabled=payload.web_search_enabled,
                max_citations=payload.max_citations,
                model_key=payload.model_key,
                actor=actor,
                request_id=request.state.request_id,
            ):
                yield format_sse_event(event=event_name, data=event_payload)
        except ValueError as exc:
            yield format_sse_event(
                event="run.failed",
                data={
                    "run_id": request.state.request_id,
                    "session_id": payload.session_id,
                    "error": str(exc),
                },
            )
        except Exception as exc:
            yield format_sse_event(
                event="run.failed",
                data={
                    "run_id": request.state.request_id,
                    "session_id": payload.session_id,
                    "error": str(exc),
                },
            )

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.get("/settings", response_model=ChatSettingsRecord)
def get_chat_settings(
    _actor: CurrentActor = Depends(require_persisted_current_actor),
    service: ChatService = Depends(chat_service_dependency),
) -> ChatSettingsRecord:
    return service.get_chat_settings()


@router.get("/sessions", response_model=ChatSessionPageRecord)
def list_chat_sessions(
    limit: int = Query(default=20, ge=1, le=50),
    cursor: str | None = Query(default=None),
    actor: CurrentActor = Depends(require_persisted_current_actor),
    service: ChatService = Depends(chat_service_dependency),
) -> ChatSessionPageRecord:
    try:
        page = service.list_sessions(actor=actor, limit=limit, cursor=cursor)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return page


@router.get("/sessions/{session_id}", response_model=ChatSessionDetailRecord)
def get_chat_session(
    session_id: UUID,
    actor: CurrentActor = Depends(require_persisted_current_actor),
    service: ChatService = Depends(chat_service_dependency),
) -> ChatSessionDetailRecord:
    try:
        session_record = service.get_session_detail(session_id=session_id, actor=actor)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return session_record


@router.post("/sessions", response_model=ChatSessionRecord, status_code=201)
def create_chat_session(
    payload: ChatSessionCreateRequest,
    actor: CurrentActor = Depends(require_persisted_current_actor),
    service: ChatService = Depends(chat_service_dependency),
) -> ChatSessionRecord:
    session_record = service.create_session(
        actor=actor,
        pseudo_id=payload.pseudo_id,
        message=payload.message,
        chat_mode=payload.chat_mode,
        connector_types=payload.connector_types,
        model_key=payload.model_key,
    )
    return session_record


@router.patch("/sessions/{session_id}", response_model=ChatSessionRecord)
def update_chat_session(
    session_id: UUID,
    payload: ChatSessionUpdateRequest,
    actor: CurrentActor = Depends(require_persisted_current_actor),
    service: ChatService = Depends(chat_service_dependency),
) -> ChatSessionRecord:
    try:
        session_record = service.update_session(
            session_id=session_id,
            actor=actor,
            title=payload.title if "title" in payload.model_fields_set else None,
            chat_mode=payload.chat_mode if "chat_mode" in payload.model_fields_set else None,
            connector_types=payload.connector_types if "connector_types" in payload.model_fields_set else None,
            model_key=payload.model_key if "model_key" in payload.model_fields_set else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return session_record


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_chat_session(
    session_id: UUID,
    actor: CurrentActor = Depends(require_persisted_current_actor),
    service: ChatService = Depends(chat_service_dependency),
) -> None:
    try:
        service.delete_session(session_id=session_id, actor=actor)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
