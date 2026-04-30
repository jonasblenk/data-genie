from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request

from app.api.dependencies import connector_service_dependency
from app.auth.service import CurrentActor, require_persisted_current_actor
from app.connectors.schemas import (
    ConnectorPluginAuthExchangeRequest,
    ConnectorPluginAuthStartRequest,
    ConnectorPluginAuthStartResponse,
    UserPluginConnectionSummary,
)
from app.connectors.service import ConnectorService

router = APIRouter()


@router.get("/plugins", response_model=list[UserPluginConnectionSummary])
def list_all_user_plugin_connections(
    actor: CurrentActor = Depends(require_persisted_current_actor),
    service: ConnectorService = Depends(connector_service_dependency),
) -> list[UserPluginConnectionSummary]:
    return [
        UserPluginConnectionSummary.model_validate(item)
        for item in service.list_all_user_plugin_connections(actor=actor)
    ]


@router.get("/plugins/{plugin_id}", response_model=list[UserPluginConnectionSummary])
def list_user_plugin_connections(
    plugin_id: str,
    actor: CurrentActor = Depends(require_persisted_current_actor),
    service: ConnectorService = Depends(connector_service_dependency),
) -> list[UserPluginConnectionSummary]:
    return [
        UserPluginConnectionSummary.model_validate(item)
        for item in service.list_user_plugin_connections(plugin_id=plugin_id, actor=actor)
    ]


@router.post("/plugins/{plugin_id}/connectors/{connector_id}/auth/start", response_model=ConnectorPluginAuthStartResponse)
def start_user_plugin_auth(
    plugin_id: str,
    connector_id: UUID,
    payload: ConnectorPluginAuthStartRequest,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_current_actor),
    service: ConnectorService = Depends(connector_service_dependency),
) -> ConnectorPluginAuthStartResponse:
    response = service.start_user_plugin_auth(
        plugin_id=plugin_id,
        connector_id=connector_id,
        redirect_uri=payload.redirect_uri,
        actor=actor,
        request_id=request.state.request_id,
    )
    return ConnectorPluginAuthStartResponse.model_validate(response)


@router.post("/plugins/{plugin_id}/connectors/{connector_id}/auth/exchange", response_model=UserPluginConnectionSummary)
def complete_user_plugin_auth(
    plugin_id: str,
    connector_id: UUID,
    payload: ConnectorPluginAuthExchangeRequest,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_current_actor),
    service: ConnectorService = Depends(connector_service_dependency),
) -> UserPluginConnectionSummary:
    summary = service.complete_user_plugin_auth(
        plugin_id=plugin_id,
        connector_id=connector_id,
        code=payload.code,
        state=payload.state,
        redirect_uri=payload.redirect_uri,
        actor=actor,
        request_id=request.state.request_id,
    )
    return UserPluginConnectionSummary.model_validate(summary)


@router.post("/plugins/{plugin_id}/connectors/{connector_id}/disconnect", response_model=UserPluginConnectionSummary)
def disconnect_user_plugin_auth(
    plugin_id: str,
    connector_id: UUID,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_current_actor),
    service: ConnectorService = Depends(connector_service_dependency),
) -> UserPluginConnectionSummary:
    summary = service.disconnect_user_plugin_auth(
        plugin_id=plugin_id,
        connector_id=connector_id,
        actor=actor,
        request_id=request.state.request_id,
    )
    return UserPluginConnectionSummary.model_validate(summary)
