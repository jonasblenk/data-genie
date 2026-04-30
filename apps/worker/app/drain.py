from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
import logging

from fastapi import Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.engine import make_url

from app.config import Settings, get_settings
from app.processor import SyncProcessor, build_default_sync_processor
from app.runtime import WorkerLoopSummary, run_worker_loop
from data_genie_shared.parsing import utcnow as _utcnow

logger = logging.getLogger("data_genie.worker.drain")


class DrainSyncJobsRequest(BaseModel):
    max_runs: int = Field(default=1, ge=1, le=100)
    requeue_stale_running_jobs: bool = False
    request_id: str | None = Field(default=None, min_length=1, max_length=128)


class DrainSyncJobsResponse(BaseModel):
    processed_runs: int
    succeeded_runs: int
    failed_runs: int
    total_document_count: int
    total_chunk_count: int
    total_fetch_seconds: float
    total_normalize_seconds: float
    total_embed_seconds: float
    total_db_write_seconds: float
    total_cleanup_seconds: float
    bottleneck_stage: str | None
    bottleneck_seconds: float
    idle_polls: int
    last_job_status: str | None
    last_job_id: str | None
    claimed_job_ids: list[str]
    processed_connector_types: list[str]
    claimed_job_count: int
    max_runs: int
    max_runs_reached: bool
    duration_seconds: float
    started_at: str
    completed_at: str
    requeued_stale_job_ids: list[str] = Field(default_factory=list)
    stale_running_job_timeout_minutes: int


ProcessorFactory = Callable[[], SyncProcessor]


def get_processor_factory() -> ProcessorFactory:
    return build_default_sync_processor


def get_worker_settings() -> Settings:
    return get_settings()


def require_worker_drain_access(
    settings: Settings = Depends(get_worker_settings),
    x_data_genie_worker_token: str | None = Header(default=None),
) -> None:
    if not settings.worker_drain_shared_secret:
        return
    if x_data_genie_worker_token != settings.worker_drain_shared_secret:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Worker drain token is required for this endpoint.",
        )


def build_drain_sync_jobs_response(
    *,
    payload: DrainSyncJobsRequest,
    processor_factory: ProcessorFactory,
    settings: Settings,
    request_id: str,
    started_at: datetime,
    run_worker_loop_fn: Callable[..., WorkerLoopSummary] = run_worker_loop,
    utcnow_fn: Callable[[], datetime] | None = None,
) -> DrainSyncJobsResponse:
    utcnow = utcnow_fn or _utcnow
    processor = processor_factory()
    logger.info(
        "worker_drain_started request_id=%s max_runs=%s requeue_stale_running_jobs=%s database=%s",
        request_id,
        payload.max_runs,
        payload.requeue_stale_running_jobs,
        _describe_database_target(getattr(settings, "database_url", "unknown")),
    )
    requeued_job_ids: list[str] = []
    if payload.requeue_stale_running_jobs:
        requeued_job_ids = processor.repository.requeue_stale_running_jobs(
            older_than_minutes=settings.stale_running_job_timeout_minutes,
        )
    if requeued_job_ids:
        logger.warning(
            "worker_requeued_stale_jobs request_id=%s count=%s job_ids=%s timeout_minutes=%s",
            request_id,
            len(requeued_job_ids),
            ",".join(requeued_job_ids),
            settings.stale_running_job_timeout_minutes,
        )
    processor.repository.record_audit_event(
        event_name="worker.drain.started",
        severity="info",
        target_type="worker_drain",
        target_id=request_id,
        request_id=request_id,
        metadata_json={
            "max_runs": payload.max_runs,
            "requeue_stale_running_jobs": payload.requeue_stale_running_jobs,
            "started_at": started_at.isoformat(),
            "requeued_stale_job_ids": requeued_job_ids,
            "stale_running_job_timeout_minutes": settings.stale_running_job_timeout_minutes,
        },
    )
    try:
        summary = run_worker_loop_fn(
            processor,
            poll_interval_seconds=0,
            max_runs=payload.max_runs,
        )
    except Exception as exc:
        failed_at = utcnow()
        logger.exception("worker_drain_failed request_id=%s", request_id)
        processor.repository.record_audit_event(
            event_name="worker.drain.failed",
            severity="error",
            target_type="worker_drain",
            target_id=request_id,
            request_id=request_id,
            metadata_json={
                "max_runs": payload.max_runs,
                "requeue_stale_running_jobs": payload.requeue_stale_running_jobs,
                "started_at": started_at.isoformat(),
                "requeued_stale_job_ids": requeued_job_ids,
                "stale_running_job_timeout_minutes": settings.stale_running_job_timeout_minutes,
                "failed_at": failed_at.isoformat(),
                "duration_seconds": round((failed_at - started_at).total_seconds(), 3),
                "error_type": type(exc).__name__,
                "error": str(exc),
            },
        )
        raise

    completed_at = utcnow()
    claimed_job_count = len(summary.claimed_job_ids)
    logger.info(
        "worker_drain_completed request_id=%s processed_runs=%s claimed_job_count=%s idle_polls=%s last_job_id=%s last_job_status=%s",
        request_id,
        summary.processed_runs,
        claimed_job_count,
        summary.idle_polls,
        summary.last_job_id,
        summary.last_job_status,
    )
    processor.repository.record_audit_event(
        event_name="worker.drain.completed",
        severity="warning" if summary.failed_runs > 0 else "info",
        target_type="worker_drain",
        target_id=request_id,
        request_id=request_id,
        metadata_json={
            "max_runs": payload.max_runs,
            "requeue_stale_running_jobs": payload.requeue_stale_running_jobs,
            "processed_runs": summary.processed_runs,
            "succeeded_runs": summary.succeeded_runs,
            "failed_runs": summary.failed_runs,
            "total_document_count": summary.total_document_count,
            "total_chunk_count": summary.total_chunk_count,
            "total_fetch_seconds": summary.total_fetch_seconds,
            "total_normalize_seconds": summary.total_normalize_seconds,
            "total_embed_seconds": summary.total_embed_seconds,
            "total_db_write_seconds": summary.total_db_write_seconds,
            "total_cleanup_seconds": summary.total_cleanup_seconds,
            "bottleneck_stage": summary.bottleneck_stage,
            "bottleneck_seconds": summary.bottleneck_seconds,
            "idle_polls": summary.idle_polls,
            "last_job_status": summary.last_job_status,
            "last_job_id": summary.last_job_id,
            "claimed_job_ids": list(summary.claimed_job_ids),
            "claimed_job_count": claimed_job_count,
            "processed_connector_types": list(summary.processed_connector_types),
            "max_runs_reached": summary.processed_runs >= payload.max_runs,
            "duration_seconds": round((completed_at - started_at).total_seconds(), 3),
            "started_at": started_at.isoformat(),
            "completed_at": completed_at.isoformat(),
            "requeued_stale_job_ids": requeued_job_ids,
            "stale_running_job_timeout_minutes": settings.stale_running_job_timeout_minutes,
        },
    )
    return DrainSyncJobsResponse(
        processed_runs=summary.processed_runs,
        succeeded_runs=summary.succeeded_runs,
        failed_runs=summary.failed_runs,
        total_document_count=summary.total_document_count,
        total_chunk_count=summary.total_chunk_count,
        total_fetch_seconds=summary.total_fetch_seconds,
        total_normalize_seconds=summary.total_normalize_seconds,
        total_embed_seconds=summary.total_embed_seconds,
        total_db_write_seconds=summary.total_db_write_seconds,
        total_cleanup_seconds=summary.total_cleanup_seconds,
        bottleneck_stage=summary.bottleneck_stage,
        bottleneck_seconds=summary.bottleneck_seconds,
        idle_polls=summary.idle_polls,
        last_job_status=summary.last_job_status,
        last_job_id=summary.last_job_id,
        claimed_job_ids=list(summary.claimed_job_ids),
        processed_connector_types=list(summary.processed_connector_types),
        claimed_job_count=claimed_job_count,
        max_runs=payload.max_runs,
        max_runs_reached=summary.processed_runs >= payload.max_runs,
        duration_seconds=round((completed_at - started_at).total_seconds(), 3),
        started_at=started_at.isoformat(),
        completed_at=completed_at.isoformat(),
        requeued_stale_job_ids=requeued_job_ids,
        stale_running_job_timeout_minutes=settings.stale_running_job_timeout_minutes,
    )


def _describe_database_target(database_url: str) -> str:
    try:
        url = make_url(database_url)
    except Exception:
        return database_url
    host = url.host or "localhost"
    port = url.port or 5432
    database = url.database or "unknown"
    return f"{host}:{port}/{database}"
