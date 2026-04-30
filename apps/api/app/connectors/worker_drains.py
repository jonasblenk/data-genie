from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any
from urllib.error import HTTPError

from fastapi import HTTPException, status

from data_genie_shared.parsing import (
    coerce_datetime as _coerce_datetime,
    read_float as _read_float,
    read_int as _read_int,
    read_string as _read_string,
    read_string_list as _read_string_list,
)


@dataclass(frozen=True, slots=True)
class WorkerDrainOperationResult:
    processed_runs: int
    succeeded_runs: int
    failed_runs: int
    total_document_count: int
    total_chunk_count: int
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
    requeued_stale_job_ids: list[str]
    stale_running_job_timeout_minutes: int


def build_worker_drain_summary(metadata_json: dict[str, Any]) -> dict[str, object]:
    return {
        "max_runs": _read_int(metadata_json.get("max_runs")),
        "processed_runs": _read_int(metadata_json.get("processed_runs")),
        "succeeded_runs": _read_int(metadata_json.get("succeeded_runs")),
        "failed_runs": _read_int(metadata_json.get("failed_runs")),
        "total_document_count": _read_int(metadata_json.get("total_document_count")),
        "total_chunk_count": _read_int(metadata_json.get("total_chunk_count")),
        "total_fetch_seconds": _read_float(metadata_json.get("total_fetch_seconds")),
        "total_normalize_seconds": _read_float(metadata_json.get("total_normalize_seconds")),
        "total_embed_seconds": _read_float(metadata_json.get("total_embed_seconds")),
        "total_db_write_seconds": _read_float(metadata_json.get("total_db_write_seconds")),
        "total_cleanup_seconds": _read_float(metadata_json.get("total_cleanup_seconds")),
        "bottleneck_stage": _read_string(metadata_json.get("bottleneck_stage")),
        "bottleneck_seconds": _read_float(metadata_json.get("bottleneck_seconds")),
        "idle_polls": _read_int(metadata_json.get("idle_polls")),
        "last_job_status": _read_string(metadata_json.get("last_job_status")),
        "last_job_id": _read_string(metadata_json.get("last_job_id")),
        "claimed_job_count": _read_int(metadata_json.get("claimed_job_count")),
        "claimed_job_ids": _read_string_list(metadata_json.get("claimed_job_ids")),
        "processed_connector_types": _read_string_list(metadata_json.get("processed_connector_types")),
        "max_runs_reached": metadata_json.get("max_runs_reached") is True,
        "duration_seconds": _read_float(metadata_json.get("duration_seconds")),
        "started_at": _coerce_datetime(metadata_json.get("started_at")),
        "completed_at": _coerce_datetime(metadata_json.get("completed_at")),
        "failed_at": _coerce_datetime(metadata_json.get("failed_at")),
        "requeued_stale_job_ids": _read_string_list(metadata_json.get("requeued_stale_job_ids")),
        "stale_running_job_timeout_minutes": _read_int(metadata_json.get("stale_running_job_timeout_minutes")),
        "error_type": _read_string(metadata_json.get("error_type")),
        "error": _read_string(metadata_json.get("error")),
    }


def normalize_base_url(value: str | None) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    return value.rstrip("/")


def require_int(payload: dict[str, Any], key: str) -> int:
    value = payload.get(key)
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail=f"Worker drain response is missing integer field {key!r}.",
    )


def require_float(payload: dict[str, Any], key: str) -> float:
    value = payload.get(key)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail=f"Worker drain response is missing numeric field {key!r}.",
    )


def require_string(payload: dict[str, Any], key: str) -> str:
    value = _read_string(payload.get(key))
    if value is not None:
        return value
    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail=f"Worker drain response is missing string field {key!r}.",
    )


def read_worker_error_detail(exc: HTTPError) -> str:
    try:
        payload = json.loads(exc.read().decode("utf-8"))
    except Exception:
        return f"status={exc.code}"
    if isinstance(payload, dict):
        detail = _read_string(payload.get("detail"))
        if detail:
            return detail
    return f"status={exc.code}"
