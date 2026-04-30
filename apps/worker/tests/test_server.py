from __future__ import annotations

from datetime import UTC, datetime
import uuid
from fastapi.testclient import TestClient
import pytest
from typing import cast

from app.main import WorkerLoopSummary
from data_genie_plugin_base import ConnectorType
from app.processor import SyncProcessor
from app.repository import SyncJobRecord
from app.server import app, get_processor_factory, get_worker_settings
from tests.in_memory_repository import InMemorySyncRepository


def empty_worker_loop_summary() -> WorkerLoopSummary:
    return WorkerLoopSummary(
        processed_runs=0,
        succeeded_runs=0,
        failed_runs=0,
        total_document_count=0,
        total_chunk_count=0,
        idle_polls=1,
        last_job_status=None,
        last_job_id=None,
        claimed_job_ids=(),
        processed_connector_types=(),
    )


def build_running_job_repository() -> InMemorySyncRepository:
    return InMemorySyncRepository(
        jobs=[
            SyncJobRecord(
                id=uuid.uuid4(),
                connector_id=uuid.uuid4(),
                status="running",
                cursor_token=None,
                stats_json={"claimed_at": datetime(2026, 3, 20, 9, 0, tzinfo=UTC).isoformat()},
                triggered_by_user_id=None,
            )
        ],
    )


def test_drain_sync_jobs_runs_bounded_loop(monkeypatch) -> None:
    captured: dict[str, object] = {}
    repository = InMemorySyncRepository()
    processor = SyncProcessor(repository)
    started_at = datetime(2026, 3, 20, 10, 0, tzinfo=UTC)
    completed_at = datetime(2026, 3, 20, 10, 0, 2, 500000, tzinfo=UTC)
    now_values = iter([started_at, completed_at])

    def fake_run_worker_loop(processor, *, poll_interval_seconds, max_runs, sleep_fn=None):
        captured["processor"] = processor
        captured["poll_interval_seconds"] = poll_interval_seconds
        captured["max_runs"] = max_runs
        return WorkerLoopSummary(
            processed_runs=2,
            succeeded_runs=1,
            failed_runs=1,
            total_document_count=4,
            total_chunk_count=12,
            total_fetch_seconds=0.25,
            total_normalize_seconds=0.75,
            total_embed_seconds=0.5,
            total_db_write_seconds=0.9,
            total_cleanup_seconds=0.1,
            bottleneck_stage="db_write",
            bottleneck_seconds=0.9,
            idle_polls=1,
            last_job_status="failed",
            last_job_id="job-2",
            claimed_job_ids=("job-1", "job-2"),
            processed_connector_types=("jira", "google_drive"),
        )

    app.dependency_overrides[get_processor_factory] = lambda: (lambda: processor)
    client = TestClient(app, raise_server_exceptions=False)

    try:
        monkeypatch.setattr("app.server.run_worker_loop", fake_run_worker_loop)
        monkeypatch.setattr("app.server._utcnow", lambda: next(now_values))
        response = client.post("/internal/sync/drain", json={"max_runs": 2})
    finally:
        app.dependency_overrides.pop(get_processor_factory, None)

    assert response.status_code == 200
    assert response.json() == {
        "processed_runs": 2,
        "succeeded_runs": 1,
        "failed_runs": 1,
        "total_document_count": 4,
        "total_chunk_count": 12,
        "total_fetch_seconds": 0.25,
        "total_normalize_seconds": 0.75,
        "total_embed_seconds": 0.5,
        "total_db_write_seconds": 0.9,
        "total_cleanup_seconds": 0.1,
        "bottleneck_stage": "db_write",
        "bottleneck_seconds": 0.9,
        "idle_polls": 1,
        "last_job_status": "failed",
        "last_job_id": "job-2",
        "claimed_job_ids": ["job-1", "job-2"],
        "processed_connector_types": ["jira", "google_drive"],
        "claimed_job_count": 2,
        "max_runs": 2,
        "max_runs_reached": True,
        "duration_seconds": 2.5,
        "started_at": "2026-03-20T10:00:00+00:00",
        "completed_at": "2026-03-20T10:00:02.500000+00:00",
        "requeued_stale_job_ids": [],
        "stale_running_job_timeout_minutes": 10,
    }
    assert captured["poll_interval_seconds"] == 0
    assert captured["max_runs"] == 2
    assert captured["processor"] is processor
    assert repository.audit_events[0]["event_name"] == "worker.drain.started"
    assert repository.audit_events[0]["metadata_json"] == {
        "max_runs": 2,
        "requeue_stale_running_jobs": False,
        "started_at": "2026-03-20T10:00:00+00:00",
        "requeued_stale_job_ids": [],
        "stale_running_job_timeout_minutes": 10,
    }
    assert repository.audit_events[1]["event_name"] == "worker.drain.completed"
    assert repository.audit_events[1]["severity"] == "warning"
    metadata = cast(dict[str, object], repository.audit_events[1]["metadata_json"])
    assert metadata["failed_runs"] == 1
    assert metadata["claimed_job_ids"] == ["job-1", "job-2"]
    assert metadata["claimed_job_count"] == 2
    assert metadata["max_runs_reached"] is True
    assert metadata["duration_seconds"] == 2.5
    assert metadata["total_fetch_seconds"] == 0.25
    assert metadata["total_embed_seconds"] == 0.5
    assert metadata["total_db_write_seconds"] == 0.9
    assert metadata["bottleneck_stage"] == "db_write"
    assert metadata["requeue_stale_running_jobs"] is False
    assert metadata["requeued_stale_job_ids"] == []
    assert metadata["stale_running_job_timeout_minutes"] == 10


def test_drain_sync_jobs_requires_shared_secret_when_configured() -> None:
    repository = InMemorySyncRepository()
    processor = SyncProcessor(repository)
    client = TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides[get_worker_settings] = lambda: type(
        "SettingsStub",
        (),
        {"worker_drain_shared_secret": "worker-secret", "stale_running_job_timeout_minutes": 10},
    )()
    app.dependency_overrides[get_processor_factory] = lambda: (lambda: processor)

    try:
        response = client.post("/internal/sync/drain", json={"max_runs": 1})
        authorized_response = client.post(
            "/internal/sync/drain",
            headers={"X-Data-Genie-Worker-Token": "worker-secret"},
            json={"max_runs": 1},
        )
    finally:
        app.dependency_overrides.pop(get_worker_settings, None)
        app.dependency_overrides.pop(get_processor_factory, None)

    assert response.status_code == 401
    assert response.json()["detail"] == "Worker drain token is required for this endpoint."
    assert authorized_response.status_code == 200


def test_drain_sync_jobs_records_failure_audit_metadata(monkeypatch) -> None:
    repository = InMemorySyncRepository()
    processor = SyncProcessor(repository)
    started_at = datetime(2026, 3, 20, 10, 0, tzinfo=UTC)
    failed_at = datetime(2026, 3, 20, 10, 0, 1, 250000, tzinfo=UTC)
    now_values = iter([started_at, failed_at])

    def fake_run_worker_loop(processor, *, poll_interval_seconds, max_runs, sleep_fn=None):
        raise RuntimeError("database unavailable")

    app.dependency_overrides[get_processor_factory] = lambda: (lambda: processor)
    client = TestClient(app, raise_server_exceptions=False)

    try:
        monkeypatch.setattr("app.server.run_worker_loop", fake_run_worker_loop)
        monkeypatch.setattr("app.server._utcnow", lambda: next(now_values))
        response = client.post("/internal/sync/drain", json={"max_runs": 2})
    finally:
        app.dependency_overrides.pop(get_processor_factory, None)

    assert response.status_code == 500
    assert repository.audit_events[0]["event_name"] == "worker.drain.started"
    assert repository.audit_events[1]["event_name"] == "worker.drain.failed"
    assert repository.audit_events[1]["severity"] == "error"
    assert repository.audit_events[1]["metadata_json"] == {
        "max_runs": 2,
        "requeue_stale_running_jobs": False,
        "started_at": "2026-03-20T10:00:00+00:00",
        "requeued_stale_job_ids": [],
        "stale_running_job_timeout_minutes": 10,
        "failed_at": "2026-03-20T10:00:01.250000+00:00",
        "duration_seconds": 1.25,
        "error_type": "RuntimeError",
        "error": "database unavailable",
    }


@pytest.mark.parametrize(
    ("payload", "expected_status", "expected_requeue_flag", "expected_requeued_ids"),
    [
        (
            {"max_runs": 1, "requeue_stale_running_jobs": True},
            "queued",
            True,
            lambda job_id: [job_id],
        ),
        (
            {"max_runs": 1},
            "running",
            False,
            lambda _job_id: [],
        ),
    ],
)
def test_drain_sync_jobs_stale_job_requeue_behavior(
    monkeypatch,
    payload,
    expected_status,
    expected_requeue_flag,
    expected_requeued_ids,
) -> None:
    repository = build_running_job_repository()
    processor = SyncProcessor(repository)
    client = TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides[get_processor_factory] = lambda: (lambda: processor)
    app.dependency_overrides[get_worker_settings] = lambda: type(
        "SettingsStub",
        (),
        {"worker_drain_shared_secret": None, "stale_running_job_timeout_minutes": 10},
    )()

    try:
        monkeypatch.setattr(
            "app.server.run_worker_loop",
            lambda processor, *, poll_interval_seconds, max_runs, sleep_fn=None: empty_worker_loop_summary(),
        )
        response = client.post("/internal/sync/drain", json=payload)
    finally:
        app.dependency_overrides.pop(get_processor_factory, None)
        app.dependency_overrides.pop(get_worker_settings, None)

    expected_job_id = str(repository.jobs[0].id)
    assert response.status_code == 200
    assert repository.jobs[0].status == expected_status
    metadata = cast(dict[str, object], repository.audit_events[0]["metadata_json"])
    payload = cast(dict[str, object], response.json())
    assert metadata["requeue_stale_running_jobs"] is expected_requeue_flag
    assert metadata["requeued_stale_job_ids"] == expected_requeued_ids(expected_job_id)
    assert payload["requeued_stale_job_ids"] == expected_requeued_ids(expected_job_id)
    assert payload["stale_running_job_timeout_minutes"] == 10


def test_drain_sync_jobs_uses_forwarded_request_id(monkeypatch) -> None:
    repository = InMemorySyncRepository()
    processor = SyncProcessor(repository)
    client = TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides[get_processor_factory] = lambda: (lambda: processor)

    try:
        monkeypatch.setattr(
            "app.server.run_worker_loop",
            lambda processor, *, poll_interval_seconds, max_runs, sleep_fn=None: empty_worker_loop_summary(),
        )
        response = client.post(
            "/internal/sync/drain",
            headers={"X-Request-ID": "req-forwarded-1"},
            json={"max_runs": 1, "request_id": "req-from-api-1"},
        )
    finally:
        app.dependency_overrides.pop(get_processor_factory, None)

    assert response.status_code == 200
    assert repository.audit_events[0]["request_id"] == "req-from-api-1"
    assert repository.audit_events[0]["target_id"] == "req-from-api-1"
    assert repository.audit_events[1]["request_id"] == "req-from-api-1"
    assert repository.audit_events[1]["target_id"] == "req-from-api-1"
