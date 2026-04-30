from data_genie_plugin_base import ConnectorType
from app.main import (
    run_worker_loop,
)
from app.processor import SyncProcessor, SyncRunSummary


class SequenceProcessor(SyncProcessor):
    def __init__(self, results) -> None:
        self.results = list(results)
        self.calls = 0

    def process_next_job(self):
        self.calls += 1
        if self.results:
            return self.results.pop(0)
        return None


def test_run_worker_loop_stops_after_idle_poll_when_bounded() -> None:
    processor = SequenceProcessor(
        [
            SyncRunSummary(
                job_id="job-1",
                connector_id="connector-1",
                connector_type="jira",
                status="succeeded",
                document_count=1,
                chunk_count=2,
            ),
            None,
        ]
    )

    summary = run_worker_loop(processor, poll_interval_seconds=1, max_runs=3)

    assert summary.processed_runs == 1
    assert summary.succeeded_runs == 1
    assert summary.failed_runs == 0
    assert summary.total_document_count == 1
    assert summary.total_chunk_count == 2
    assert summary.total_fetch_seconds == 0.0
    assert summary.total_embed_seconds == 0.0
    assert summary.total_db_write_seconds == 0.0
    assert summary.idle_polls == 1
    assert summary.last_job_status == "succeeded"
    assert summary.last_job_id == "job-1"
    assert summary.claimed_job_ids == ("job-1",)
    assert summary.processed_connector_types == ("jira",)
    assert processor.calls == 2


def test_run_worker_loop_honors_max_runs_without_sleeping() -> None:
    processor = SequenceProcessor(
        [
            SyncRunSummary(
                job_id="job-1",
                connector_id="connector-1",
                connector_type="jira",
                status="succeeded",
                document_count=1,
                chunk_count=2,
            ),
            SyncRunSummary(
                job_id="job-2",
                connector_id="connector-2",
                connector_type="google_drive",
                status="failed",
                document_count=0,
                chunk_count=0,
            ),
        ]
    )
    sleep_calls: list[int] = []

    summary = run_worker_loop(
        processor,
        poll_interval_seconds=5,
        max_runs=2,
        sleep_fn=lambda seconds: sleep_calls.append(seconds),
    )

    assert summary.processed_runs == 2
    assert summary.succeeded_runs == 1
    assert summary.failed_runs == 1
    assert summary.total_document_count == 1
    assert summary.total_chunk_count == 2
    assert summary.total_fetch_seconds == 0.0
    assert summary.total_embed_seconds == 0.0
    assert summary.total_db_write_seconds == 0.0
    assert summary.idle_polls == 0
    assert summary.last_job_status == "failed"
    assert summary.last_job_id == "job-2"
    assert summary.claimed_job_ids == ("job-1", "job-2")
    assert summary.processed_connector_types == ("jira", "google_drive")
    assert sleep_calls == []
