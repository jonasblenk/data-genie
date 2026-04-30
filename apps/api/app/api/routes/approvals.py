from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request

from app.api.dependencies import approval_service_dependency
from app.approvals.schemas import (
    ApprovalConnectorRecord,
    ApprovalRecord,
    CreateApprovalRequest,
    DecisionRequest,
    UpdateApprovalRequest,
)
from app.approvals.service import ApprovalService
from app.auth.service import CurrentActor, require_persisted_current_actor

router = APIRouter()


@router.get("", response_model=list[ApprovalRecord])
def list_approvals(
    actor: CurrentActor = Depends(require_persisted_current_actor),
    service: ApprovalService = Depends(approval_service_dependency),
) -> list[ApprovalRecord]:
    return [ApprovalRecord.model_validate(item) for item in service.list_approvals(actor=actor)]


@router.get("/connectors", response_model=list[ApprovalConnectorRecord])
def list_approval_connectors(
    actor: CurrentActor = Depends(require_persisted_current_actor),
    service: ApprovalService = Depends(approval_service_dependency),
) -> list[ApprovalConnectorRecord]:
    return [
        ApprovalConnectorRecord.model_validate(item)
        for item in service.list_approval_connectors(actor=actor)
    ]


@router.post("", response_model=ApprovalRecord, status_code=201)
def create_approval(
    payload: CreateApprovalRequest,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_current_actor),
    service: ApprovalService = Depends(approval_service_dependency),
) -> ApprovalRecord:
    approval = service.create_approval(
        connector_id=UUID(payload.connector_id),
        session_id=UUID(payload.session_id) if payload.session_id else None,
        tool_name=payload.tool_name,
        request_payload=payload.request_payload,
        actor=actor,
        request_id=request.state.request_id,
    )
    return ApprovalRecord.model_validate(approval)


@router.patch("/{approval_id}", response_model=ApprovalRecord)
def update_approval(
    approval_id: UUID,
    payload: UpdateApprovalRequest,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_current_actor),
    service: ApprovalService = Depends(approval_service_dependency),
) -> ApprovalRecord:
    approval = service.update(
        approval_id=approval_id,
        request_payload=payload.request_payload,
        actor=actor,
        request_id=request.state.request_id,
    )
    return ApprovalRecord.model_validate(approval)


@router.post("/{approval_id}/approve", response_model=ApprovalRecord)
def approve_approval(    approval_id: UUID,
    payload: DecisionRequest,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_current_actor),
    service: ApprovalService = Depends(approval_service_dependency),
) -> ApprovalRecord:
    approval = service.approve(
        approval_id=approval_id,
        actor=actor,
        request_id=request.state.request_id,
        reason=payload.reason,
    )
    return ApprovalRecord.model_validate(approval)


@router.post("/{approval_id}/reject", response_model=ApprovalRecord)
def reject_approval(
    approval_id: UUID,
    payload: DecisionRequest,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_current_actor),
    service: ApprovalService = Depends(approval_service_dependency),
) -> ApprovalRecord:
    approval = service.reject(
        approval_id=approval_id,
        actor=actor,
        request_id=request.state.request_id,
        reason=payload.reason,
    )
    return ApprovalRecord.model_validate(approval)


@router.post("/{approval_id}/execute", response_model=ApprovalRecord)
def execute_approval(
    approval_id: UUID,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_current_actor),
    service: ApprovalService = Depends(approval_service_dependency),
) -> ApprovalRecord:
    approval = service.execute(
        approval_id=approval_id,
        actor=actor,
        request_id=request.state.request_id,
    )
    return ApprovalRecord.model_validate(approval)
