from __future__ import annotations

from dataclasses import dataclass
import time

from app.config import get_settings
from app.processor import SyncProcessor
from app.sync import build_sync_plan, execute_connector_sync
from data_genie_plugin_base import ConnectorType


def build_runtime_summary() -> str:
    settings = get_settings()
    return (
        f"{settings.app_name} bootstrapped in {settings.app_env} mode "
        f"with a {settings.sync_interval_minutes}-minute sync cadence."
    )


def build_connector_runtime_summary(connector_type: ConnectorType) -> str:
    plan = build_sync_plan(connector_type)
    return (
        f"{plan.connector_type} sync supports_mcp_actions={str(plan.supports_mcp_actions).lower()} "
        f"with {len(plan.steps)} staged steps."
    )


def build_sync_execution_summary(connector_type: ConnectorType, payloads: list[dict[str, object]]) -> str:
    result = execute_connector_sync(connector_type, payloads, chunk_size=320, chunk_overlap=32)
    return (
        f"{result.connector_type} sync normalized {result.document_count} documents "
        f"into {result.chunk_count} chunk candidates."
    )


@dataclass(frozen=True, slots=True)
class WorkerLoopSummary:
    processed_runs: int
    succeeded_runs: int
    failed_runs: int
    total_document_count: int
    total_chunk_count: int
    idle_polls: int
    last_job_status: str | None
    last_job_id: str | None
    claimed_job_ids: tuple[str, ...]
    processed_connector_types: tuple[ConnectorType, ...]
    total_fetch_seconds: float = 0.0
    total_normalize_seconds: float = 0.0
    total_embed_seconds: float = 0.0
    total_db_write_seconds: float = 0.0
    total_cleanup_seconds: float = 0.0
    bottleneck_stage: str | None = None
    bottleneck_seconds: float = 0.0


def run_worker_loop(
    processor: SyncProcessor,
    *,
    poll_interval_seconds: int,
    max_runs: int | None = None,
    sleep_fn=time.sleep,
) -> WorkerLoopSummary:
    processed_runs = 0
    succeeded_runs = 0
    failed_runs = 0
    total_document_count = 0
    total_chunk_count = 0
    total_fetch_seconds = 0.0
    total_normalize_seconds = 0.0
    total_embed_seconds = 0.0
    total_db_write_seconds = 0.0
    total_cleanup_seconds = 0.0
    idle_polls = 0
    last_job_status: str | None = None
    last_job_id: str | None = None
    claimed_job_ids: list[str] = []
    processed_connector_types: list[ConnectorType] = []
    seen_connector_types: set[ConnectorType] = set()

    while max_runs is None or processed_runs < max_runs:
        summary = processor.process_next_job()
        if summary is None:
            idle_polls += 1
            if max_runs is not None:
                break
            sleep_fn(poll_interval_seconds)
            continue

        processed_runs += 1
        if summary.status == "succeeded":
            succeeded_runs += 1
        elif summary.status == "failed":
            failed_runs += 1
        total_document_count += summary.document_count
        total_chunk_count += summary.chunk_count
        total_fetch_seconds += summary.fetch_seconds
        total_normalize_seconds += summary.normalize_seconds
        total_embed_seconds += summary.embed_seconds
        total_db_write_seconds += summary.db_write_seconds
        total_cleanup_seconds += summary.cleanup_seconds
        last_job_status = summary.status
        last_job_id = summary.job_id
        claimed_job_ids.append(summary.job_id)
        if summary.connector_type not in seen_connector_types:
            seen_connector_types.add(summary.connector_type)
            processed_connector_types.append(summary.connector_type)

    timing_totals = {
        "fetch": total_fetch_seconds,
        "normalize": total_normalize_seconds,
        "embedding": total_embed_seconds,
        "db_write": total_db_write_seconds,
        "cleanup": total_cleanup_seconds,
    }
    bottleneck_stage, bottleneck_seconds = max(timing_totals.items(), key=lambda item: item[1])

    return WorkerLoopSummary(
        processed_runs=processed_runs,
        succeeded_runs=succeeded_runs,
        failed_runs=failed_runs,
        total_document_count=total_document_count,
        total_chunk_count=total_chunk_count,
        total_fetch_seconds=round(total_fetch_seconds, 3),
        total_normalize_seconds=round(total_normalize_seconds, 3),
        total_embed_seconds=round(total_embed_seconds, 3),
        total_db_write_seconds=round(total_db_write_seconds, 3),
        total_cleanup_seconds=round(total_cleanup_seconds, 3),
        bottleneck_stage=bottleneck_stage,
        bottleneck_seconds=round(bottleneck_seconds, 3),
        idle_polls=idle_polls,
        last_job_status=last_job_status,
        last_job_id=last_job_id,
        claimed_job_ids=tuple(claimed_job_ids),
        processed_connector_types=tuple(processed_connector_types),
    )
