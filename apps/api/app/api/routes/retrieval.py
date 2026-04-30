from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.api.dependencies import retrieval_service_dependency
from app.auth.service import CurrentActor, require_persisted_current_actor
from app.retrieval.schemas import RetrievalQueryRequest, RetrievalResponse, RetrievalResult
from app.retrieval.service import RetrievalService

router = APIRouter()


@router.post("/query", response_model=RetrievalResponse)
def query_retrieval_index(
    payload: RetrievalQueryRequest,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_current_actor),
    service: RetrievalService = Depends(retrieval_service_dependency),
) -> RetrievalResponse:
    results = service.search(
        query=payload.query,
        principal_ids=actor.principal_ids,
        limit=payload.limit,
        connector_types=payload.connector_types,
        lexical_enabled=payload.lexical_enabled,
        actor=actor,
        request_id=request.state.request_id,
    )
    return RetrievalResponse(
        query=payload.query.strip(),
        results=[RetrievalResult.model_validate(result) for result in results],
    )
