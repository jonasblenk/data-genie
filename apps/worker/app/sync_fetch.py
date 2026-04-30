from __future__ import annotations

from time import monotonic
from typing import Any, Protocol

from app.fetchers import ConnectorFetcher, FetchResult
from app.repository import ConnectorRecord
from app.sync_progress import SyncProgressTracker
from data_genie_plugin_base import ConnectorType


class ProcessPayloadBatch(Protocol):
    def __call__(
        self,
        *,
        connector: ConnectorRecord,
        connector_type: ConnectorType,
        payloads: tuple[dict[str, object], ...],
        batch_state: Any,
    ) -> set[str]:
        ...


class SyncFetchRunner:
    def __init__(
        self,
        *,
        fetcher: ConnectorFetcher,
        process_payload_batch: ProcessPayloadBatch,
        progress_tracker: SyncProgressTracker,
        batch_state: Any,
    ) -> None:
        self.fetcher = fetcher
        self.process_payload_batch = process_payload_batch
        self.progress_tracker = progress_tracker
        self.batch_state = batch_state

    def execute(
        self,
        *,
        fetch_connector: ConnectorRecord,
        persist_connector: ConnectorRecord,
        cursor_token_value: str | None,
        cursor_state_value: dict[str, object] | None,
        progress_suffix: str | None = None,
    ) -> tuple[FetchResult, float, set[str]]:
        streamed_processing_seconds = 0.0
        retained_external_ids: set[str] = set()

        def handle_payload_batch(
            payloads: tuple[dict[str, object], ...],
            _raw_documents: dict[str, dict[str, object]],
        ) -> None:
            nonlocal streamed_processing_seconds
            processing_started_at = monotonic()
            retained_external_ids.update(
                self.process_payload_batch(
                    connector=persist_connector,
                    connector_type=persist_connector.connector_type,
                    payloads=payloads,
                    batch_state=self.batch_state,
                )
            )
            streamed_processing_seconds += monotonic() - processing_started_at
            self._publish_processed_batch(progress_suffix=progress_suffix)
            self.progress_tracker.raise_if_cancel_requested(
                force=True,
                message="Sync stopped during batch processing",
            )

        def handle_fetch_progress(progress: dict[str, object]) -> None:
            self.progress_tracker.publish(
                phase=str(progress.get("phase") or "fetching"),
                message=(
                    str(progress["message"])
                    if isinstance(progress.get("message"), str)
                    else None
                ),
                extra_stats={
                    key: value
                    for key, value in progress.items()
                    if key not in {"phase", "message"}
                },
            )
            self.progress_tracker.raise_if_cancel_requested(message="Sync stop requested during fetch")

        self.progress_tracker.publish(
            phase="fetching",
            force=True,
            message=(
                "Fetching source data"
                if progress_suffix is None
                else f"Fetching source data for {progress_suffix}"
            ),
        )
        self.progress_tracker.raise_if_cancel_requested(force=True)
        fetch_started_at = monotonic()
        fetch_result = self.fetcher.fetch(
            fetch_connector,
            cursor_token=cursor_token_value,
            cursor_state=cursor_state_value,
            batch_handler=handle_payload_batch,
            progress_handler=handle_fetch_progress,
        )
        fetch_seconds = max(0.0, monotonic() - fetch_started_at - streamed_processing_seconds)
        if fetch_result.payloads:
            retained_external_ids.update(
                self.process_payload_batch(
                    connector=persist_connector,
                    connector_type=persist_connector.connector_type,
                    payloads=fetch_result.payloads,
                    batch_state=self.batch_state,
                )
            )
            self._publish_processed_batch(progress_suffix=progress_suffix)
            self.progress_tracker.raise_if_cancel_requested(
                force=True,
                message="Sync stopped during batch processing",
            )
        return fetch_result, fetch_seconds, retained_external_ids

    def _publish_processed_batch(self, *, progress_suffix: str | None) -> None:
        self.progress_tracker.publish(
            phase="processing",
            message=(
                f"Processed batch {self.batch_state.batch_count}"
                if progress_suffix is None
                else f"Processed batch {self.batch_state.batch_count} for {progress_suffix}"
            ),
            force=True,
        )
