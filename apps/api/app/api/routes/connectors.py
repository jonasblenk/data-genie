from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from app.api.dependencies import connector_service_dependency
from app.auth.service import CurrentActor, require_persisted_admin_actor
from app.connectors.schemas import (
    ConnectorCatalogEntry,
    ConnectorPluginActionRequest,
    ConnectorPluginAuthExchangeRequest,
    ConnectorPluginAuthStartRequest,
    ConnectorPluginAuthStartResponse,
    ConnectorSummary,
    CreateConnectorRequest,
    DrainWorkerRequest,
    ManualSyncRequest,
    OperationsSummary,
    SyncJobSummary,
    UpdateConnectorRequest,
    WorkerDrainEventSummary,
)
from app.connectors.service import ConnectorService

router = APIRouter()


@router.get("/plugins", response_model=list[ConnectorCatalogEntry])
def list_connector_plugins(
    _actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: ConnectorService = Depends(connector_service_dependency),
) -> list[ConnectorCatalogEntry]:
    return service.list_catalog()


@router.get("", response_model=list[ConnectorSummary])
def list_connectors(
    _actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: ConnectorService = Depends(connector_service_dependency),
) -> list[ConnectorSummary]:
    return service.list_connectors()


@router.get("/worker-drains", response_model=list[WorkerDrainEventSummary])
def list_worker_drains(
    _actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: ConnectorService = Depends(connector_service_dependency),
) -> list[WorkerDrainEventSummary]:
    return service.list_worker_drains()


@router.get("/operations/summary", response_model=OperationsSummary)
def get_operations_summary(
    _actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: ConnectorService = Depends(connector_service_dependency),
) -> OperationsSummary:
    return service.get_operations_summary()


@router.post("/operations/drain", response_model=WorkerDrainEventSummary)
def trigger_worker_drain(
    payload: DrainWorkerRequest,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: ConnectorService = Depends(connector_service_dependency),
) -> WorkerDrainEventSummary:
    summary = service.trigger_worker_drain(
        max_runs=payload.max_runs,
        requeue_stale_running_jobs=payload.requeue_stale_running_jobs,
        actor=actor,
        request_id=request.state.request_id,
    )
    return WorkerDrainEventSummary.model_validate(
        {
            "id": UUID(int=0),
            "event_name": "worker.drain.requested",
            "severity": "info",
            "request_id": request.state.request_id,
            "target_id": request.state.request_id,
            "metadata_json": {
                "max_runs": payload.max_runs,
                "requeue_stale_running_jobs": payload.requeue_stale_running_jobs,
            },
            "summary": summary,
            "created_at": datetime.now(tz=UTC),
        }
    )


@router.post("", response_model=ConnectorSummary, status_code=201)
def create_connector(
    payload: CreateConnectorRequest,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: ConnectorService = Depends(connector_service_dependency),
) -> ConnectorSummary:
    connector = service.create_connector(
        plugin_id=payload.plugin_id,
        name=payload.name,
        config_json=payload.config_json,
        credential=None if payload.credential is None else payload.credential.model_dump(),
        actor=actor,
        request_id=request.state.request_id,
    )
    return connector


@router.post("/{connector_id}/plugins/{plugin_id}/auth/start", response_model=ConnectorPluginAuthStartResponse)
def start_connector_plugin_auth(
    connector_id: UUID,
    plugin_id: str,
    payload: ConnectorPluginAuthStartRequest,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: ConnectorService = Depends(connector_service_dependency),
) -> ConnectorPluginAuthStartResponse:
    response = service.start_connector_plugin_auth(
        connector_id=connector_id,
        plugin_id=plugin_id,
        redirect_uri=payload.redirect_uri,
        actor=actor,
        request_id=request.state.request_id,
    )
    return response


@router.post("/{connector_id}/plugins/{plugin_id}/auth/exchange", response_model=ConnectorSummary)
def complete_connector_plugin_auth(
    connector_id: UUID,
    plugin_id: str,
    payload: ConnectorPluginAuthExchangeRequest,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: ConnectorService = Depends(connector_service_dependency),
) -> ConnectorSummary:
    connector = service.complete_connector_plugin_auth(
        connector_id=connector_id,
        plugin_id=plugin_id,
        code=payload.code,
        state=payload.state,
        redirect_uri=payload.redirect_uri,
        actor=actor,
        request_id=request.state.request_id,
    )
    return connector


@router.get("/{connector_id}", response_model=ConnectorSummary)
def get_connector(
    connector_id: UUID,
    _actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: ConnectorService = Depends(connector_service_dependency),
) -> ConnectorSummary:
    return service.get_connector(connector_id)


@router.patch("/{connector_id}", response_model=ConnectorSummary)
def update_connector(
    connector_id: UUID,
    payload: UpdateConnectorRequest,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: ConnectorService = Depends(connector_service_dependency),
) -> ConnectorSummary:
    connector = service.update_connector(
        connector_id=connector_id,
        name=payload.name,
        config_json=payload.config_json,
        credential=None if payload.credential is None else payload.credential.model_dump(),
        actor=actor,
        request_id=request.state.request_id,
    )
    return connector


@router.get("/{connector_id}/plugins/{plugin_id}/resources/{resource_key}", response_model=object)
def list_connector_plugin_resource(
    connector_id: UUID,
    plugin_id: str,
    resource_key: str,
    _actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: ConnectorService = Depends(connector_service_dependency),
) -> object:
    return service.list_connector_plugin_resource(
        connector_id=connector_id,
        plugin_id=plugin_id,
        resource_key=resource_key,
    )


@router.post("/{connector_id}/plugins/{plugin_id}/actions/{action_key}", response_model=object)
def run_connector_plugin_action(
    connector_id: UUID,
    plugin_id: str,
    action_key: str,
    payload: ConnectorPluginActionRequest,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: ConnectorService = Depends(connector_service_dependency),
) -> object:
    return service.run_connector_plugin_action(
        connector_id=connector_id,
        plugin_id=plugin_id,
        action_key=action_key,
        payload=payload.payload,
        actor=actor,
        request_id=request.state.request_id,
    )


@router.post("/{connector_id}/sync", response_model=SyncJobSummary, status_code=202)
def trigger_connector_sync(
    connector_id: UUID,
    payload: ManualSyncRequest,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: ConnectorService = Depends(connector_service_dependency),
) -> SyncJobSummary:
    sync_job = service.enqueue_sync(
        connector_id=connector_id,
        cursor_token=payload.cursor_token,
        full_sync=payload.full_sync,
        actor=actor,
        request_id=request.state.request_id,
    )
    return sync_job


@router.post("/{connector_id}/jobs/{job_id}/cancel", response_model=SyncJobSummary)
def cancel_connector_sync_job(
    connector_id: UUID,
    job_id: UUID,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: ConnectorService = Depends(connector_service_dependency),
) -> object:
    sync_job = service.cancel_sync_job(
        connector_id=connector_id,
        job_id=job_id,
        actor=actor,
        request_id=request.state.request_id,
    )
    return sync_job


@router.get("/{connector_id}/jobs", response_model=list[SyncJobSummary])
def list_connector_jobs(
    connector_id: UUID,
    _actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: ConnectorService = Depends(connector_service_dependency),
) -> object:
    return service.list_sync_jobs(connector_id)
