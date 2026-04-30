from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
import json
from socket import timeout as SocketTimeout
from typing import Any, Mapping, cast
from uuid import UUID, uuid4
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.service import CurrentActor, ensure_actor_persisted
from app.config import get_settings
from app.connectors.credentials import validate_connector_credential
from app.connectors.operations import build_operations_summary
from app.connectors import plugin_dispatch
from app.connectors.worker_drains import (
    WorkerDrainOperationResult,
    build_worker_drain_summary,
    normalize_base_url,
    read_worker_error_detail,
    require_float,
    require_int,
    require_string,
)
from data_genie_plugin_base import ConnectorType
from app.db.models import (
    AuditActorType,
    AuditEvent,
    AuditSeverity,
    Connector,
    ConnectorActorIdentity,
    ConnectorCredential,
    ConnectorUserOAuthCredential,
    ConnectorStatus,
    SyncJob,
    SyncJobStatus,
)
from data_genie_plugin_base.api_runtime import get_plugin_registry
from data_genie_plugin_base.api_runtime.base import supports_connector_health
from app.connectors.schemas import (
    ConnectorCatalogEntry,
    ConnectorPluginAuthStartResponse,
    ConnectorSummary,
    OperationsSummary,
    SyncJobSummary,
    WorkerDrainEventSummary,
)
from data_genie_shared.parsing import coerce_datetime as _coerce_datetime, read_int as _read_int, read_string as _read_string, read_string_list as _read_string_list

logger = logging.getLogger("data_genie.connectors")


@dataclass(slots=True)
class ConnectorService:
    session: Session

    def list_catalog(self) -> list[ConnectorCatalogEntry]:
        registry = get_plugin_registry()
        return [ConnectorCatalogEntry.model_validate(plugin.metadata.to_catalog_entry()) for plugin in registry.list_plugins()]

    def list_connectors(self) -> list[ConnectorSummary]:
        connectors = self.session.execute(
            select(Connector).order_by(Connector.created_at.desc())
        ).scalars().all()
        return [ConnectorSummary.model_validate(self._serialize_connector(connector)) for connector in connectors]

    def get_connector(self, connector_id: UUID) -> ConnectorSummary:
        connector = self._get_connector_model(connector_id)
        return ConnectorSummary.model_validate(self._serialize_connector(connector))

    def list_worker_drains(self, *, limit: int = 10) -> list[WorkerDrainEventSummary]:
        events = self.session.execute(
            select(AuditEvent)
            .where(
                AuditEvent.event_name.in_(("worker.drain.completed", "worker.drain.failed")),
                AuditEvent.actor_type == AuditActorType.SERVICE,
                AuditEvent.actor_id == "worker",
            )
            .order_by(AuditEvent.created_at.desc())
            .limit(limit)
        ).scalars().all()
        return [WorkerDrainEventSummary.model_validate(self._serialize_worker_drain_event(event)) for event in events]

    def get_operations_summary(self) -> OperationsSummary:
        return build_operations_summary(
            connectors=self.list_connectors(),
            worker_drains=self.list_worker_drains(limit=10),
        )

    def create_connector(
        self,
        *,
        plugin_id: str,
        name: str,
        config_json: dict[str, object],
        credential: Mapping[str, str | None] | None,
        actor: CurrentActor,
        request_id: str,
    ) -> ConnectorSummary:
        plugin = get_plugin_registry().get_by_id(plugin_id)
        connector_type = plugin.connector_type
        normalized_credential = validate_connector_credential(
            connector_type=connector_type,
            credential=credential,
            require_credential=True,
        )
        actor = ensure_actor_persisted(self.session, actor)
        config_json = plugin.normalize_config(config_json)
        plugin.validate_config(config_json)
        connector = Connector(
            connector_type=connector_type,
            name=name,
            config_json=config_json,
            status=ConnectorStatus.PENDING,
            created_by_user_id=actor.user_id,
        )
        if connector.id is None:
            connector.id = uuid4()
        self.session.add(connector)
        self.session.flush()

        if normalized_credential is not None:
            self.session.add(
                ConnectorCredential(
                    connector_id=connector.id,
                    auth_kind=normalized_credential["auth_kind"],
                    env_ref=normalized_credential["env_ref"],
                    value=normalized_credential["value"],
                )
            )
            plugin.after_credential_upsert(
                service=self,
                connector=connector,
                credential=ConnectorCredential(
                    connector_id=connector.id,
                    auth_kind=normalized_credential["auth_kind"],
                    env_ref=normalized_credential["env_ref"],
                    value=normalized_credential["value"],
                ),
                actor_email=actor.email,
            )

        self.session.add(
            AuditEvent(
                event_name="connector.created",
                actor_type=AuditActorType.USER,
                actor_id=actor.email,
                request_id=request_id,
                target_type="connector",
                target_id=str(connector.id),
                metadata_json={
                    "connector_type": connector_type,
                    "has_credentials": credential is not None,
                },
            )
        )
        self.session.commit()
        self.session.refresh(connector)
        logger.info("connector.created", extra={"connector_id": str(connector.id), "request_id": request_id})
        return _validate_connector_summary(self._serialize_connector(connector))

    def start_connector_plugin_auth(
        self,
        *,
        connector_id: UUID,
        plugin_id: str,
        redirect_uri: str,
        actor: CurrentActor,
        request_id: str,
    ) -> ConnectorPluginAuthStartResponse:
        return plugin_dispatch.start_connector_plugin_auth(
            service=self,
            connector_id=connector_id,
            plugin_id=plugin_id,
            redirect_uri=redirect_uri,
            actor=actor,
            request_id=request_id,
        )

    def list_user_plugin_connections(self, *, plugin_id: str, actor: CurrentActor) -> list[dict[str, object]]:
        return plugin_dispatch.list_user_plugin_connections(service=self, plugin_id=plugin_id, actor=actor)

    def list_all_user_plugin_connections(self, *, actor: CurrentActor) -> list[dict[str, object]]:
        return plugin_dispatch.list_all_user_plugin_connections(service=self, actor=actor)

    def start_user_plugin_auth(
        self,
        *,
        plugin_id: str,
        connector_id: UUID,
        redirect_uri: str,
        actor: CurrentActor,
        request_id: str,
    ) -> dict[str, str]:
        return plugin_dispatch.start_user_plugin_auth(
            service=self,
            plugin_id=plugin_id,
            connector_id=connector_id,
            redirect_uri=redirect_uri,
            actor=actor,
            request_id=request_id,
        )

    def complete_connector_plugin_auth(
        self,
        *,
        connector_id: UUID,
        plugin_id: str,
        code: str,
        state: str,
        redirect_uri: str,
        actor: CurrentActor,
        request_id: str,
    ) -> ConnectorSummary:
        return _validate_connector_summary(plugin_dispatch.complete_connector_plugin_auth(
            service=self,
            connector_id=connector_id,
            plugin_id=plugin_id,
            code=code,
            state=state,
            redirect_uri=redirect_uri,
            actor=actor,
            request_id=request_id,
        ))

    def complete_user_plugin_auth(
        self,
        *,
        plugin_id: str,
        connector_id: UUID,
        code: str,
        state: str,
        redirect_uri: str,
        actor: CurrentActor,
        request_id: str,
    ) -> dict[str, object]:
        return plugin_dispatch.complete_user_plugin_auth(
            service=self,
            plugin_id=plugin_id,
            connector_id=connector_id,
            code=code,
            state=state,
            redirect_uri=redirect_uri,
            actor=actor,
            request_id=request_id,
        )

    def disconnect_user_plugin_auth(
        self,
        *,
        plugin_id: str,
        connector_id: UUID,
        actor: CurrentActor,
        request_id: str,
    ) -> dict[str, object]:
        return plugin_dispatch.disconnect_user_plugin_auth(
            service=self,
            plugin_id=plugin_id,
            connector_id=connector_id,
            actor=actor,
            request_id=request_id,
        )

    def sync_connector_plugin_identity(
        self,
        *,
        plugin_id: str,
        connector_id: UUID,
        actor: CurrentActor,
        request_id: str,
    ) -> dict[str, object]:
        return plugin_dispatch.sync_connector_plugin_identity(
            service=self,
            plugin_id=plugin_id,
            connector_id=connector_id,
            actor=actor,
            request_id=request_id,
        )

    def update_connector(
        self,
        *,
        connector_id: UUID,
        name: str | None,
        config_json: dict[str, object] | None,
        credential: Mapping[str, str | None] | None,
        actor: CurrentActor,
        request_id: str,
    ) -> ConnectorSummary:
        connector = self._get_connector_model(connector_id)
        plugin = get_plugin_registry().get_by_connector_type(connector.connector_type)
        normalized_credential = validate_connector_credential(connector_type=connector.connector_type, credential=credential)
        actor = ensure_actor_persisted(self.session, actor)
        updated_fields: list[str] = []
        credential_action = "unchanged"
        next_config_json = config_json

        if config_json is not None:
            next_config_json = plugin.normalize_config(config_json)
            plugin.validate_config(next_config_json)
            next_config_json = plugin.prepare_config_update(
                current_config_json=connector.config_json,
                next_config_json=next_config_json,
            )

        if name is not None and name != connector.name:
            connector.name = name
            updated_fields.append("name")

        if next_config_json is not None and next_config_json != connector.config_json:
            connector.config_json = next_config_json
            updated_fields.append("config_json")

        existing_credential = self._get_connector_credential_model(connector.id)
        if normalized_credential is not None:
            if existing_credential is None:
                existing_credential = ConnectorCredential(
                    connector_id=connector.id,
                    auth_kind=normalized_credential["auth_kind"],
                    env_ref=normalized_credential["env_ref"],
                    value=normalized_credential["value"],
                )
                self.session.add(existing_credential)
                credential_action = "created"
                updated_fields.append("credential")
            elif (
                existing_credential.auth_kind != normalized_credential["auth_kind"]
                or existing_credential.env_ref != normalized_credential["env_ref"]
                or _read_string(getattr(existing_credential, "value", None)) != normalized_credential["value"]
            ):
                existing_credential.auth_kind = normalized_credential["auth_kind"]
                existing_credential.env_ref = normalized_credential["env_ref"]
                existing_credential.value = normalized_credential["value"]
                existing_credential.rotated_at = datetime.now(tz=UTC)
                credential_action = "rotated"
                updated_fields.append("credential")

        if not updated_fields:
            return _validate_connector_summary(self._serialize_connector(connector))

        if "credential" in updated_fields or "config_json" in updated_fields:
            plugin.after_credential_upsert(
                service=self,
                connector=connector,
                credential=self._get_connector_credential_model(connector.id),
                actor_email=actor.email,
            )

        self.session.add(
            AuditEvent(
                event_name="connector.updated",
                actor_type=AuditActorType.USER,
                actor_id=actor.email,
                request_id=request_id,
                target_type="connector",
                target_id=str(connector.id),
                metadata_json={
                    "updated_fields": updated_fields,
                    "credential_action": credential_action,
                },
            )
        )
        self.session.commit()
        self.session.refresh(connector)
        logger.info(
            "connector.updated",
            extra={
                "connector_id": str(connector.id),
                "updated_fields": updated_fields,
                "request_id": request_id,
            },
        )
        return _validate_connector_summary(self._serialize_connector(connector))

    def list_connector_plugin_resource(
        self,
        *,
        connector_id: UUID,
        plugin_id: str,
        resource_key: str,
    ) -> object:
        return plugin_dispatch.list_connector_plugin_resource(
            service=self,
            connector_id=connector_id,
            plugin_id=plugin_id,
            resource_key=resource_key,
        )

    def run_connector_plugin_action(
        self,
        *,
        connector_id: UUID,
        plugin_id: str,
        action_key: str,
        payload: dict[str, object],
        actor: CurrentActor,
        request_id: str,
    ) -> object:
        return plugin_dispatch.run_connector_plugin_action(
            service=self,
            connector_id=connector_id,
            plugin_id=plugin_id,
            action_key=action_key,
            payload=payload,
            actor=actor,
            request_id=request_id,
        )

    def enqueue_sync(
        self,
        *,
        connector_id: UUID,
        cursor_token: str | None,
        full_sync: bool,
        actor: CurrentActor,
        request_id: str,
        trigger: str = "manual",
        extra_stats: dict[str, object] | None = None,
    ) -> SyncJobSummary:
        actor = ensure_actor_persisted(self.session, actor)
        connector = self._get_connector_model(connector_id)
        job = self._enqueue_sync_job(
            connector=connector,
            cursor_token=cursor_token,
            full_sync=full_sync,
            actor=actor,
            request_id=request_id,
            trigger=trigger,
            extra_stats=extra_stats,
        )
        if job.id is None:
            job.id = uuid4()
        self.session.add(
            AuditEvent(
                event_name="connector.sync_queued",
                actor_type=AuditActorType.USER,
                actor_id=actor.email,
                request_id=request_id,
                target_type="connector",
                target_id=str(connector.id),
                metadata_json={
                    "sync_job_status": SyncJobStatus.QUEUED.value,
                    "cursor_token": cursor_token,
                    "full_sync": full_sync,
                    "trigger": trigger,
                    **(extra_stats or {}),
                },
            )
        )
        self.session.commit()
        self.session.refresh(job)
        logger.info(
            "connector.sync_queued",
            extra={"connector_id": str(connector.id), "sync_job_id": str(job.id), "request_id": request_id},
        )
        return _validate_sync_job_summary(self._serialize_sync_job(job))

    def list_sync_jobs(self, connector_id: UUID) -> list[SyncJobSummary]:
        self._get_connector_model(connector_id)
        jobs = self.session.execute(
            select(SyncJob)
            .where(SyncJob.connector_id == connector_id)
            .order_by(SyncJob.created_at.desc())
        ).scalars().all()
        return [SyncJobSummary.model_validate(self._serialize_sync_job(job)) for job in jobs]

    def cancel_sync_job(
        self,
        *,
        connector_id: UUID,
        job_id: UUID,
        actor: CurrentActor,
        request_id: str,
    ) -> SyncJobSummary:
        actor = ensure_actor_persisted(self.session, actor)
        self._get_connector_model(connector_id)
        job = self._get_connector_sync_job_model(
            connector_id=connector_id,
            job_id=job_id,
            with_for_update=True,
        )
        now = datetime.now(tz=UTC)
        stats_json = _read_sync_job_stats(job)
        cancel_requested_at = now.isoformat()
        next_stats_json = {
            **stats_json,
            "cancel_requested_at": stats_json.get("cancel_requested_at") or cancel_requested_at,
            "cancel_requested_by": actor.email,
            "cancel_requested_by_user_id": None if actor.user_id is None else str(actor.user_id),
            "cancel_request_id": request_id,
        }

        if job.status == SyncJobStatus.QUEUED:
            next_stats_json.update(
                {
                    "cancelled_at": cancel_requested_at,
                    "progress": {
                        "phase": "cancelled",
                        "document_count": _read_int(stats_json.get("document_count")) or 0,
                        "chunk_count": _read_int(stats_json.get("chunk_count")) or 0,
                        "processed_batch_count": _read_int(stats_json.get("processed_batch_count")) or 0,
                        "payload_count": _read_int(stats_json.get("payload_count")) or 0,
                        "message": "Sync cancelled before worker claim",
                    },
                    "last_progress_at": cancel_requested_at,
                }
            )
            job.status = SyncJobStatus.CANCELLED
            job.finished_at = now
            job.stats_json = next_stats_json
            self.session.add(
                AuditEvent(
                    event_name="connector.sync_cancelled",
                    actor_type=AuditActorType.USER,
                    actor_id=actor.email,
                    request_id=request_id,
                    target_type="sync_job",
                    target_id=str(job.id),
                    metadata_json={
                        "connector_id": str(connector_id),
                        "status": SyncJobStatus.CANCELLED.value,
                    },
                )
            )
        elif job.status == SyncJobStatus.RUNNING:
            if _read_sync_job_cancel_requested_at(job) is None:
                job.stats_json = next_stats_json
                self.session.add(
                    AuditEvent(
                        event_name="connector.sync_cancel_requested",
                        actor_type=AuditActorType.USER,
                        actor_id=actor.email,
                        request_id=request_id,
                        target_type="sync_job",
                        target_id=str(job.id),
                        metadata_json={
                            "connector_id": str(connector_id),
                            "status": SyncJobStatus.RUNNING.value,
                        },
                    )
                )
        else:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only queued or running sync jobs can be cancelled.",
            )

        self.session.commit()
        self.session.refresh(job)
        return _validate_sync_job_summary(self._serialize_sync_job(job))

    def trigger_worker_drain(
        self,
        *,
        max_runs: int,
        requeue_stale_running_jobs: bool,
        actor: CurrentActor,
        request_id: str,
    ) -> dict[str, object]:
        settings = get_settings()
        worker_base_url = normalize_base_url(settings.worker_base_url)
        if worker_base_url is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Worker drain is not configured for this API environment.",
            )

        actor = ensure_actor_persisted(self.session, actor)
        request_headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-Request-ID": request_id,
        }
        if settings.worker_drain_shared_secret:
            request_headers["X-Data-Genie-Worker-Token"] = settings.worker_drain_shared_secret

        request = Request(
            url=f"{worker_base_url}/internal/sync/drain",
            method="POST",
            headers=request_headers,
            data=json.dumps(
                {
                    "max_runs": max_runs,
                    "requeue_stale_running_jobs": requeue_stale_running_jobs,
                    "request_id": request_id,
                }
            ).encode("utf-8"),
        )
        try:
            with urlopen(request, timeout=settings.worker_request_timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            logger.warning(
                "worker_drain_request_failed request_id=%s worker_url=%s status=%s detail=%s",
                request_id,
                request.full_url,
                exc.code,
                read_worker_error_detail(exc),
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Worker drain request failed: {read_worker_error_detail(exc)}",
            ) from exc
        except (URLError, TimeoutError, SocketTimeout) as exc:
            logger.warning(
                "worker_drain_request_unreachable request_id=%s worker_url=%s error_type=%s error=%s",
                request_id,
                request.full_url,
                type(exc).__name__,
                str(exc),
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Worker drain request could not reach the worker service.",
            ) from exc

        if not isinstance(payload, dict):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Worker drain response was not a JSON object.",
            )

        summary = WorkerDrainOperationResult(
            processed_runs=require_int(payload, "processed_runs"),
            succeeded_runs=require_int(payload, "succeeded_runs"),
            failed_runs=require_int(payload, "failed_runs"),
            total_document_count=require_int(payload, "total_document_count"),
            total_chunk_count=require_int(payload, "total_chunk_count"),
            idle_polls=require_int(payload, "idle_polls"),
            last_job_status=_read_string(payload.get("last_job_status")),
            last_job_id=_read_string(payload.get("last_job_id")),
            claimed_job_ids=_read_string_list(payload.get("claimed_job_ids")),
            processed_connector_types=_read_string_list(payload.get("processed_connector_types")),
            claimed_job_count=require_int(payload, "claimed_job_count"),
            max_runs=require_int(payload, "max_runs"),
            max_runs_reached=bool(payload.get("max_runs_reached")),
            duration_seconds=require_float(payload, "duration_seconds"),
            started_at=require_string(payload, "started_at"),
            completed_at=require_string(payload, "completed_at"),
            requeued_stale_job_ids=_read_string_list(payload.get("requeued_stale_job_ids")),
            stale_running_job_timeout_minutes=require_int(payload, "stale_running_job_timeout_minutes"),
        )

        self.session.add(
            AuditEvent(
                event_name="worker.drain.requested",
                actor_type=AuditActorType.USER,
                actor_id=actor.email,
                severity=AuditSeverity.INFO,
                request_id=request_id,
                target_type="worker_drain",
                target_id=request_id,
                metadata_json={
                    "max_runs": summary.max_runs,
                    "requeue_stale_running_jobs": requeue_stale_running_jobs,
                    "processed_runs": summary.processed_runs,
                    "failed_runs": summary.failed_runs,
                    "claimed_job_count": summary.claimed_job_count,
                    "processed_connector_types": summary.processed_connector_types,
                },
            )
        )
        self.session.commit()

        return {
            "max_runs": summary.max_runs,
            "processed_runs": summary.processed_runs,
            "succeeded_runs": summary.succeeded_runs,
            "failed_runs": summary.failed_runs,
            "total_document_count": summary.total_document_count,
            "total_chunk_count": summary.total_chunk_count,
            "idle_polls": summary.idle_polls,
            "last_job_status": summary.last_job_status,
            "last_job_id": summary.last_job_id,
            "claimed_job_count": summary.claimed_job_count,
            "claimed_job_ids": summary.claimed_job_ids,
            "processed_connector_types": summary.processed_connector_types,
            "max_runs_reached": summary.max_runs_reached,
            "duration_seconds": summary.duration_seconds,
            "started_at": _coerce_datetime(summary.started_at),
            "completed_at": _coerce_datetime(summary.completed_at),
            "failed_at": None,
            "requeued_stale_job_ids": summary.requeued_stale_job_ids,
            "stale_running_job_timeout_minutes": summary.stale_running_job_timeout_minutes,
            "error": None,
        }

    def _get_connector_model(self, connector_id: UUID) -> Connector:
        connector = self.session.get(Connector, connector_id)
        if connector is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Connector not found.",
            )
        return connector

    def _get_connector_sync_job_model(
        self,
        *,
        connector_id: UUID,
        job_id: UUID,
        with_for_update: bool = False,
    ) -> SyncJob:
        statement = select(SyncJob).where(
            SyncJob.id == job_id,
            SyncJob.connector_id == connector_id,
        )
        if with_for_update:
            statement = statement.with_for_update()
        job = self.session.execute(statement).scalar_one_or_none()
        if job is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Sync job not found.",
            )
        return job

    def _get_connector_credential_model(self, connector_id: UUID) -> ConnectorCredential | None:
        return self.session.execute(
            select(ConnectorCredential)
            .where(ConnectorCredential.connector_id == connector_id)
            .order_by(ConnectorCredential.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()

    def _get_connector_actor_identity_model_by_kind(
        self,
        *,
        connector_id: UUID,
        user_id: UUID,
        identity_kind: str,
    ) -> ConnectorActorIdentity | None:
        return self.session.execute(
            select(ConnectorActorIdentity)
            .where(
                ConnectorActorIdentity.connector_id == connector_id,
                ConnectorActorIdentity.user_id == user_id,
                ConnectorActorIdentity.identity_kind == identity_kind,
            )
            .order_by(
                ConnectorActorIdentity.last_verified_at.desc().nullslast(),
                ConnectorActorIdentity.updated_at.desc(),
                ConnectorActorIdentity.created_at.desc(),
            )
            .limit(1)
        ).scalar_one_or_none()

    def _get_user_oauth_credential_model_by_provider(
        self,
        *,
        connector_id: UUID,
        user_id: UUID,
        provider: str,
    ) -> ConnectorUserOAuthCredential | None:
        return self.session.execute(
            select(ConnectorUserOAuthCredential)
            .where(
                ConnectorUserOAuthCredential.connector_id == connector_id,
                ConnectorUserOAuthCredential.user_id == user_id,
                ConnectorUserOAuthCredential.provider == provider,
            )
            .order_by(ConnectorUserOAuthCredential.updated_at.desc())
            .limit(1)
        ).scalar_one_or_none()

    def _enqueue_sync_job(
        self,
        *,
        connector: Connector,
        cursor_token: str | None,
        full_sync: bool,
        actor: CurrentActor,
        request_id: str,
        trigger: str,
        extra_stats: dict[str, object] | None = None,
    ) -> SyncJob:
        job = SyncJob(
            connector_id=connector.id,
            status=SyncJobStatus.QUEUED,
            triggered_by_user_id=actor.user_id,
            cursor_token=cursor_token,
            stats_json={
                "trigger": trigger,
                "full_sync": full_sync,
                "requested_by": actor.email,
                "request_id": request_id,
                **(extra_stats or {}),
            },
        )
        self.session.add(job)
        return job

    def _serialize_connector(self, connector: Connector) -> dict[str, Any]:
        stale_timeout_minutes = max(get_settings().stale_running_job_timeout_minutes, 1)
        credential = self._get_connector_credential_model(connector.id)
        latest_sync_job_model = self.session.execute(
            select(SyncJob)
            .where(SyncJob.connector_id == connector.id)
            .order_by(SyncJob.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        completed_sync_job_model = self.session.execute(
            select(SyncJob)
            .where(
                SyncJob.connector_id == connector.id,
                SyncJob.status.in_((SyncJobStatus.SUCCEEDED, SyncJobStatus.FAILED, SyncJobStatus.CANCELLED)),
            )
            .order_by(SyncJob.finished_at.desc().nullslast(), SyncJob.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        latest_success_job_model = self.session.execute(
            select(SyncJob)
            .where(SyncJob.connector_id == connector.id, SyncJob.status == SyncJobStatus.SUCCEEDED)
            .order_by(SyncJob.finished_at.desc().nullslast(), SyncJob.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        latest_failure_job_model = self.session.execute(
            select(SyncJob)
            .where(SyncJob.connector_id == connector.id, SyncJob.status == SyncJobStatus.FAILED)
            .order_by(SyncJob.finished_at.desc().nullslast(), SyncJob.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        backlog_jobs_result = self.session.execute(
            select(SyncJob).where(
                SyncJob.connector_id == connector.id,
                SyncJob.status.in_((SyncJobStatus.QUEUED, SyncJobStatus.RUNNING)),
            )
            .order_by(SyncJob.created_at.asc())
        )
        backlog_jobs = backlog_jobs_result.scalars().all()
        completed_statuses = self.session.execute(
            select(SyncJob.status)
            .where(
                SyncJob.connector_id == connector.id,
                SyncJob.status.in_((SyncJobStatus.SUCCEEDED, SyncJobStatus.FAILED, SyncJobStatus.CANCELLED)),
            )
            .order_by(SyncJob.finished_at.desc().nullslast(), SyncJob.created_at.desc())
        ).scalars().all()
        sync_state = connector.config_json.get("sync_state") if isinstance(connector.config_json, dict) else None
        sync_state_cursor_token = (
            sync_state.get("cursor_token")
            if isinstance(sync_state, dict) and isinstance(sync_state.get("cursor_token"), str)
            else None
        )
        sync_state_source_cursor = None
        if isinstance(sync_state, dict):
            source_cursor = sync_state.get("source_cursor")
            if isinstance(source_cursor, dict):
                sync_state_source_cursor = cast(dict[str, object], dict(source_cursor))
        latest_sync_stats = latest_sync_job_model.stats_json if latest_sync_job_model is not None else {}
        if not isinstance(latest_sync_stats, dict):
            latest_sync_stats = {}
        latest_cursor_strategy = _read_string(latest_sync_stats.get("cursor_strategy"))
        latest_removed_document_count = _read_int(latest_sync_stats.get("removed_document_count")) or 0
        latest_fail_closed_removed_document_count = _read_fail_closed_removed_document_count(
            latest_sync_stats,
            latest_removed_document_count=latest_removed_document_count,
        )
        latest_out_of_scope_count = _read_int(latest_sync_stats.get("out_of_scope_count")) or 0
        latest_ambiguous_scope_count = _read_int(latest_sync_stats.get("ambiguous_scope_count")) or 0
        latest_ambiguous_acl_count = _read_int(latest_sync_stats.get("ambiguous_acl_count")) or 0
        latest_acl_hidden_count = _read_int(latest_sync_stats.get("acl_hidden_count")) or 0
        plugin = get_plugin_registry().get_by_connector_type(connector.connector_type)
        if supports_connector_health(plugin):
            plugin_health = plugin.build_connector_plugin_health(
                service=self,
                connector=connector,
                latest_sync_stats=latest_sync_stats,
            )
            plugin_attention_reasons = list(
                plugin.build_connector_attention_reasons(
                    service=self,
                    connector=connector,
                    latest_sync_stats=latest_sync_stats,
                    plugin_health=plugin_health,
                )
            )
        else:
            plugin_health = {}
            plugin_attention_reasons = []
        queued_backlog_jobs = [job for job in backlog_jobs if job.status == SyncJobStatus.QUEUED]
        running_jobs = [job for job in backlog_jobs if job.status == SyncJobStatus.RUNNING]
        stale_running_jobs = [
            job
            for job in running_jobs
            if _is_sync_job_stale(job, stale_after_minutes=stale_timeout_minutes)
        ]
        queued_job_count = len(queued_backlog_jobs)
        running_job_count = len(running_jobs)
        stale_running_job_count = len(stale_running_jobs)
        oldest_backlog_job_at = None if not queued_backlog_jobs else queued_backlog_jobs[0].created_at
        oldest_backlog_age_minutes = _calculate_backlog_age_minutes(oldest_backlog_job_at)
        backlog_age_band = _classify_backlog_age(oldest_backlog_age_minutes)
        latest_running_job_last_progress_at = None
        for running_job in running_jobs:
            last_progress_at = _read_sync_job_last_progress_at(running_job)
            if last_progress_at is None:
                continue
            if latest_running_job_last_progress_at is None or last_progress_at > latest_running_job_last_progress_at:
                latest_running_job_last_progress_at = last_progress_at
        consecutive_failure_count = 0
        for job_status in completed_statuses:
            if job_status != SyncJobStatus.FAILED:
                break
            consecutive_failure_count += 1
        last_completed_status = None if completed_sync_job_model is None else completed_sync_job_model.status
        attention_reasons = _build_connector_attention_reasons(
            connector_status=connector.status,
            has_credentials=credential is not None,
            backlog_job_count=queued_job_count,
            running_job_count=running_job_count,
            stale_running_job_count=stale_running_job_count,
            backlog_age_band=backlog_age_band,
            consecutive_failure_count=consecutive_failure_count,
            last_completed_status=last_completed_status,
            latest_removed_document_count=latest_removed_document_count,
            latest_fail_closed_removed_document_count=latest_fail_closed_removed_document_count,
            latest_ambiguous_scope_count=latest_ambiguous_scope_count,
            latest_ambiguous_acl_count=latest_ambiguous_acl_count,
            latest_acl_hidden_count=latest_acl_hidden_count,
        )
        attention_reasons.extend(plugin_attention_reasons)
        if latest_fail_closed_removed_document_count > 0:
            attention_reasons.append("fail_closed_acl_removals")
        is_healthy = len(attention_reasons) == 0
        try:
            plugin_entry = plugin.metadata.to_catalog_entry()
        except KeyError:
            plugin_entry = None
        return {
            "id": connector.id,
            "connector_type": connector.connector_type,
            "plugin_id": connector.connector_type if plugin_entry is None else plugin_entry["plugin_id"],
            "name": connector.name,
            "status": connector.status,
            "config_json": connector.config_json,
            "created_by_user_id": connector.created_by_user_id,
            "has_credentials": credential is not None,
            "credential": None if credential is None else self._serialize_connector_credential(credential),
            "plugin": plugin_entry,
            "health": {
                "sync_state_cursor_token": sync_state_cursor_token,
                "sync_state_source_cursor": sync_state_source_cursor,
                "plugin_health": plugin_health,
                "last_success_at": None
                if latest_success_job_model is None
                else latest_success_job_model.finished_at or latest_success_job_model.created_at,
                "last_failure_at": None
                if latest_failure_job_model is None
                else latest_failure_job_model.finished_at or latest_failure_job_model.created_at,
                "last_failure_message": None
                if latest_failure_job_model is None
                else latest_failure_job_model.error_message,
                "last_completed_job_status": last_completed_status,
                "queued_job_count": queued_job_count,
                "running_job_count": running_job_count,
                "stale_running_job_count": stale_running_job_count,
                "backlog_job_count": queued_job_count,
                "oldest_backlog_job_at": oldest_backlog_job_at,
                "oldest_backlog_age_minutes": oldest_backlog_age_minutes,
                "backlog_age_band": backlog_age_band,
                "latest_running_job_last_progress_at": latest_running_job_last_progress_at,
                "consecutive_failure_count": consecutive_failure_count,
                "latest_cursor_strategy": latest_cursor_strategy,
                "latest_removed_document_count": latest_removed_document_count,
                "latest_fail_closed_removed_document_count": latest_fail_closed_removed_document_count,
                "latest_out_of_scope_count": latest_out_of_scope_count,
                "latest_ambiguous_scope_count": latest_ambiguous_scope_count,
                "latest_ambiguous_acl_count": latest_ambiguous_acl_count,
                "latest_acl_hidden_count": latest_acl_hidden_count,
                "attention_reasons": attention_reasons,
                "is_healthy": is_healthy,
            },
            "latest_sync_job": None
            if latest_sync_job_model is None
            else self._serialize_sync_job(latest_sync_job_model),
            "created_at": connector.created_at,
            "updated_at": connector.updated_at,
        }

    @staticmethod
    def _serialize_connector_credential(credential: ConnectorCredential) -> dict[str, Any]:
        return {
            "auth_kind": credential.auth_kind,
            "env_ref": (
                credential.env_ref
                if credential.auth_kind != "oauth_refresh_token"
                else None
            ),
            "has_value": _read_string(getattr(credential, "value", None)) is not None,
            "created_at": credential.created_at,
            "rotated_at": credential.rotated_at,
        }

    @staticmethod
    def _serialize_sync_job(job: SyncJob) -> dict[str, Any]:
        stats_json = dict(job.stats_json or {}) if isinstance(job.stats_json, dict) else {}
        is_cancel_requested = job.status == SyncJobStatus.RUNNING and _read_sync_job_cancel_requested_at(job) is not None
        is_stale = _is_sync_job_stale(
            job,
            stale_after_minutes=max(get_settings().stale_running_job_timeout_minutes, 1),
        ) if not is_cancel_requested else False
        progress: dict[str, object] = (
            cast(dict[str, object], stats_json.get("progress"))
            if isinstance(stats_json.get("progress"), dict)
            else {}
        )
        return {
            "id": job.id,
            "connector_id": job.connector_id,
            "status": job.status,
            "triggered_by_user_id": job.triggered_by_user_id,
            "cursor_token": job.cursor_token,
            "stats_json": stats_json,
            "error_message": job.error_message,
            "started_at": job.started_at,
            "finished_at": job.finished_at,
            "created_at": job.created_at,
            "display_status": "stopping" if is_cancel_requested else "stale" if is_stale else _read_sync_job_status_value(job.status),
            "is_stale": is_stale,
            "last_progress_at": _read_sync_job_last_progress_at(job),
            "progress_document_count": _read_int(progress.get("document_count"))
            or _read_int(stats_json.get("document_count"))
            or 0,
            "progress_chunk_count": _read_int(progress.get("chunk_count"))
            or _read_int(stats_json.get("chunk_count"))
            or 0,
            "progress_processed_batch_count": _read_int(progress.get("processed_batch_count"))
            or _read_int(stats_json.get("processed_batch_count"))
            or 0,
            "progress_phase": _read_string(progress.get("phase")),
            "progress_message": _read_string(progress.get("message")),
        }

    @staticmethod
    def _serialize_worker_drain_event(event: AuditEvent) -> dict[str, object]:
        severity = event.severity
        if isinstance(severity, AuditSeverity):
            severity_value = severity.value
        else:
            severity_value = str(severity)
        metadata_json = dict(event.metadata_json or {})

        return {
            "id": event.id,
            "event_name": event.event_name,
            "severity": severity_value,
            "request_id": event.request_id,
            "target_id": event.target_id,
            "metadata_json": metadata_json,
            "summary": build_worker_drain_summary(metadata_json),
            "created_at": event.created_at,
        }


def get_connector_service(session: Session) -> ConnectorService:
    return ConnectorService(session=session)


def _calculate_backlog_age_minutes(oldest_backlog_job_at: datetime | None) -> int | None:
    if oldest_backlog_job_at is None:
        return None
    age_seconds = max((datetime.now(tz=UTC) - oldest_backlog_job_at).total_seconds(), 0.0)
    return int(age_seconds // 60)


def _classify_backlog_age(oldest_backlog_age_minutes: int | None) -> str | None:
    if oldest_backlog_age_minutes is None:
        return None
    if oldest_backlog_age_minutes >= 180:
        return "stalled"
    if oldest_backlog_age_minutes >= 60:
        return "aging"
    return "fresh"


def _build_connector_attention_reasons(
    *,
    connector_status: ConnectorStatus,
    has_credentials: bool,
    backlog_job_count: int,
    running_job_count: int,
    stale_running_job_count: int,
    backlog_age_band: str | None,
    consecutive_failure_count: int,
    last_completed_status: SyncJobStatus | None,
    latest_removed_document_count: int,
    latest_fail_closed_removed_document_count: int,
    latest_ambiguous_scope_count: int,
    latest_ambiguous_acl_count: int,
    latest_acl_hidden_count: int,
) -> list[str]:
    reasons: list[str] = []
    if not has_credentials:
        reasons.append("missing_credentials")
    if connector_status == ConnectorStatus.ERROR:
        reasons.append("connector_error")
    if consecutive_failure_count >= 2:
        reasons.append("repeated_failures")
    if stale_running_job_count > 0:
        reasons.append("stale_running_job")
    if backlog_job_count > 0 and backlog_age_band == "stalled":
        reasons.append("stalled_backlog")
    elif backlog_job_count > 0 and backlog_age_band == "aging":
        reasons.append("aging_backlog")
    if backlog_job_count > 0 and running_job_count == 0:
        reasons.append("queued_without_worker")
    if last_completed_status == SyncJobStatus.FAILED and "repeated_failures" not in reasons:
        reasons.append("latest_run_failed")
    if latest_ambiguous_scope_count > 0:
        reasons.append("scope_gaps_detected")
    if latest_ambiguous_acl_count > 0 or latest_acl_hidden_count > 0:
        reasons.append("acl_gaps_detected")
    return reasons


def _read_fail_closed_removed_document_count(
    stats_json: dict[str, object],
    *,
    latest_removed_document_count: int,
) -> int:
    explicit_count = _read_int(stats_json.get("fail_closed_removed_document_count"))
    if explicit_count is not None:
        return explicit_count

    latest_ambiguous_acl_count = _read_int(stats_json.get("ambiguous_acl_count")) or 0
    latest_acl_hidden_count = _read_int(stats_json.get("acl_hidden_count")) or 0
    if latest_removed_document_count > 0 and (latest_ambiguous_acl_count > 0 or latest_acl_hidden_count > 0):
        return latest_removed_document_count
    return 0


def _read_sync_job_status_value(value: SyncJobStatus | str) -> str:
    if isinstance(value, SyncJobStatus):
        return value.value
    return str(value)


def _read_sync_job_stats(job: SyncJob) -> dict[str, object]:
    return dict(job.stats_json or {}) if isinstance(job.stats_json, dict) else {}


def _read_sync_job_last_progress_at(job: SyncJob) -> datetime | None:
    stats_json = _read_sync_job_stats(job)
    return _coerce_datetime(stats_json.get("last_progress_at")) or _coerce_datetime(
        stats_json.get("claimed_at")
    )


def _read_sync_job_cancel_requested_at(job: SyncJob) -> datetime | None:
    stats_json = _read_sync_job_stats(job)
    return _coerce_datetime(stats_json.get("cancel_requested_at"))


def _is_sync_job_stale(job: SyncJob, *, stale_after_minutes: int) -> bool:
    if job.status != SyncJobStatus.RUNNING:
        return False
    started_at = job.started_at if isinstance(job.started_at, datetime) else None
    last_activity_at = _read_sync_job_last_progress_at(job) or started_at
    if last_activity_at is None:
        return False
    return (datetime.now(tz=UTC) - last_activity_at).total_seconds() >= max(stale_after_minutes, 1) * 60


def _validate_connector_summary(payload: Any) -> ConnectorSummary:
    try:
        return ConnectorSummary.model_validate(payload)
    except ValidationError:
        if isinstance(payload, Mapping):
            return cast(ConnectorSummary, dict(payload))
        raise


def _validate_sync_job_summary(payload: Any) -> SyncJobSummary:
    try:
        return SyncJobSummary.model_validate(payload)
    except ValidationError:
        if isinstance(payload, Mapping):
            return cast(SyncJobSummary, dict(payload))
        raise


def _require_non_empty_text(value: str, *, field_name: str) -> str:
    normalized = _read_string(value)
    if normalized is not None:
        return normalized
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"{field_name} is required.",
    )
