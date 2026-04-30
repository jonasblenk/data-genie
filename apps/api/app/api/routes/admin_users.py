from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.dependencies import admin_user_service_dependency
from app.admin_users.schemas import AdminUserSummary, CreateAdminUserRequest, UpdateAdminUserRequest
from app.admin_users.service import AdminUserService
from app.auth.service import CurrentActor, require_persisted_admin_actor

router = APIRouter()


@router.get("", response_model=list[AdminUserSummary])
def list_admin_users(
    _actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: AdminUserService = Depends(admin_user_service_dependency),
) -> list[AdminUserSummary]:
    return [AdminUserSummary.model_validate(user) for user in service.list_users()]


@router.post("", response_model=AdminUserSummary, status_code=status.HTTP_201_CREATED)
def create_admin_user(
    payload: CreateAdminUserRequest,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: AdminUserService = Depends(admin_user_service_dependency),
) -> AdminUserSummary:
    return AdminUserSummary.model_validate(
        service.create_user(
            email=payload.email,
            display_name=payload.display_name,
            role=payload.role,
            actor=actor,
            request_id=request.state.request_id,
        )
    )


@router.patch("/{user_id}", response_model=AdminUserSummary)
def update_admin_user(
    user_id: UUID,
    payload: UpdateAdminUserRequest,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: AdminUserService = Depends(admin_user_service_dependency),
) -> AdminUserSummary:
    return AdminUserSummary.model_validate(
        service.update_user_role(
            user_id=user_id,
            role=payload.role,
            actor=actor,
            request_id=request.state.request_id,
        )
    )


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_admin_user(
    user_id: UUID,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: AdminUserService = Depends(admin_user_service_dependency),
) -> Response:
    service.delete_user(
        user_id=user_id,
        actor=actor,
        request_id=request.state.request_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
