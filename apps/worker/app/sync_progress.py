from __future__ import annotations

from time import monotonic
from typing import Protocol
import uuid

from app.repository import SyncRepository
from data_genie_shared.parsing import utcnow as _utcnow

JOB_PROGRESS_HEARTBEAT_SECONDS = 10.0


class SyncJobCancelled(RuntimeError):
    pass


class BatchProgressState(Protocol):
    payload_count: int
    batch_count: int
    document_count: int
    chunk_count: int


class SyncProgressTracker:
    def __init__(
        self,
        *,
        repository: SyncRepository,
        job_id: uuid.UUID,
        batch_state: BatchProgressState,
        job_stats: dict[str, object],
    ) -> None:
        self.repository = repository
        self.job_id = job_id
        self.batch_state = batch_state
        self.job_stats = dict(job_stats)
        self._last_progress_write_at = 0.0
        self._last_cancellation_check_at = 0.0

    def publish(
        self,
        *,
        phase: str,
        force: bool = False,
        message: str | None = None,
        extra_stats: dict[str, object] | None = None,
    ) -> None:
        now = _utcnow().isoformat()
        progress = {
            "phase": phase,
            "document_count": self.batch_state.document_count,
            "chunk_count": self.batch_state.chunk_count,
            "processed_batch_count": self.batch_state.batch_count,
            "payload_count": self.batch_state.payload_count,
        }
        if message:
            progress["message"] = message
        if extra_stats:
            progress.update(extra_stats)
        self.job_stats = {
            **self.job_stats,
            "last_progress_at": now,
            "progress": progress,
        }
        elapsed = monotonic() - self._last_progress_write_at
        if force or elapsed >= JOB_PROGRESS_HEARTBEAT_SECONDS:
            self.repository.update_job_progress(job_id=self.job_id, stats_json=self.job_stats)
            self._last_progress_write_at = monotonic()

    def raise_if_cancel_requested(
        self,
        *,
        force: bool = False,
        message: str = "Sync stop requested",
    ) -> None:
        elapsed = monotonic() - self._last_cancellation_check_at
        if not force and elapsed < JOB_PROGRESS_HEARTBEAT_SECONDS:
            return
        current_job = self.repository.get_job(self.job_id)
        self._last_cancellation_check_at = monotonic()
        if current_job is None:
            return
        self.job_stats = {
            **self.job_stats,
            **dict(current_job.stats_json or {}),
        }
        if current_job.status == "cancelled" or _is_cancel_requested(self.job_stats):
            raise SyncJobCancelled(message)


def _is_cancel_requested(stats_json: dict[str, object]) -> bool:
    value = stats_json.get("cancel_requested_at")
    return isinstance(value, str) and bool(value.strip())
