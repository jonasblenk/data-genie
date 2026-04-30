import argparse

from app.config import get_settings
from app.logging_utils import configure_worker_logging
from app.runtime import (
    WorkerLoopSummary,
    build_connector_runtime_summary,
    build_runtime_summary,
    build_sync_execution_summary,
    run_worker_loop,
)
from app.processor import build_default_sync_processor

__all__ = [
    "WorkerLoopSummary",
    "build_runtime_summary",
    "build_connector_runtime_summary",
    "build_sync_execution_summary",
    "run_worker_loop",
    "main",
]


def main() -> None:
    settings = get_settings()
    configure_worker_logging(level_name=settings.log_level)
    parser = argparse.ArgumentParser(description="Data Genie worker runtime.")
    parser.add_argument(
        "--sync-once",
        action="store_true",
        help="Claim and process a single queued sync job.",
    )
    parser.add_argument(
        "--run-loop",
        action="store_true",
        help="Poll continuously for queued sync jobs.",
    )
    parser.add_argument(
        "--max-runs",
        type=int,
        default=None,
        help="Stop after processing this many jobs. Useful with --run-loop for bounded drains.",
    )
    parser.add_argument(
        "--poll-interval-seconds",
        type=int,
        default=settings.sync_interval_minutes * 60,
        help="Seconds to wait between idle queue polls in loop mode.",
    )
    args = parser.parse_args()

    if args.sync_once:
        summary = build_default_sync_processor().process_next_job()
        if summary is None:
            print("No queued sync jobs found.")
            return
        print(
            f"Processed {summary.connector_type} sync job {summary.job_id} "
            f"with status={summary.status}, documents={summary.document_count}, chunks={summary.chunk_count}."
        )
        return

    if args.run_loop:
        loop_summary = run_worker_loop(
            build_default_sync_processor(),
            poll_interval_seconds=args.poll_interval_seconds,
            max_runs=args.max_runs,
        )
        print(
            f"Worker loop processed_runs={loop_summary.processed_runs} "
            f"succeeded_runs={loop_summary.succeeded_runs} "
            f"failed_runs={loop_summary.failed_runs} "
            f"documents={loop_summary.total_document_count} "
            f"chunks={loop_summary.total_chunk_count} "
            f"idle_polls={loop_summary.idle_polls} "
            f"last_job_status={loop_summary.last_job_status or 'none'} "
            f"last_job_id={loop_summary.last_job_id or 'none'}."
        )
        return

    print(build_runtime_summary())


if __name__ == "__main__":
    main()
