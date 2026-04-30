from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
import hashlib
import logging
from time import monotonic
from typing import cast

from app.embeddings import EmbeddingProvider, build_repository_embedding_provider
from app.fetchers import ConnectorFetcher, build_default_connector_fetcher
from data_genie_plugin_base import ConnectorType
from data_genie_plugin_base.worker_runtime import get_plugin_registry
from data_genie_plugin_base.worker_runtime.base import PartitionSyncPlan, PartitionSyncResult
from app.repository import ConnectorRecord, SqlSyncRepository, SyncRepository
from app.sync import ConnectorSyncExecutionResult, execute_connector_sync
from app.sync_fetch import SyncFetchRunner
from app.sync_progress import SyncJobCancelled, SyncProgressTracker
from app.sync_stats import SyncRunSummary, round_timing, round_timing_map, select_bottleneck
from data_genie_shared.parsing import utcnow as _utcnow

logger = logging.getLogger("data_genie.worker.processor")


class EmbeddingSyncFailed(RuntimeError):
    pass


@dataclass(slots=True)
class BatchProcessingState:
    payload_count: int = 0
    batch_count: int = 0
    document_count: int = 0
    chunk_count: int = 0
    retained_external_ids: set[str] = field(default_factory=set)
    normalize_seconds: float = 0.0
    embed_seconds: float = 0.0
    db_write_seconds: float = 0.0


class SyncProcessor:
    def __init__(
        self,
        repository: SyncRepository,
        *,
        fetcher: ConnectorFetcher | None = None,
        embedding_provider: EmbeddingProvider | None = None,
    ) -> None:
        self.repository = repository
        self.fetcher = fetcher or build_default_connector_fetcher(
            persist_connector_credential=lambda connector, secret_ref: self.repository.rotate_connector_credential(
                connector_id=connector.id,
                credential_value=secret_ref,
            ),
        )
        self.embedding_provider = embedding_provider or build_repository_embedding_provider(self.repository)

    def process_next_job(self) -> SyncRunSummary | None:
        claimed_job = self.repository.claim_next_queued_job()
        if claimed_job is None:
            logger.info("worker_no_queued_job_found")
            return None

        connector = self.repository.get_connector(claimed_job.connector_id)
        request_id = f"sync-job:{claimed_job.id}"
        logger.info(
            "worker_claimed_job job_id=%s connector_id=%s connector_type=%s",
            claimed_job.id,
            claimed_job.connector_id,
            connector.connector_type,
        )
        self.repository.record_audit_event(
            event_name="sync.started",
            severity="info",
            target_type="sync_job",
            target_id=str(claimed_job.id),
            request_id=request_id,
            metadata_json={"connector_id": str(claimed_job.connector_id)},
        )

        batch_state = BatchProcessingState()
        progress_tracker = SyncProgressTracker(
            repository=self.repository,
            job_id=claimed_job.id,
            batch_state=batch_state,
            job_stats=claimed_job.stats_json,
        )

        try:
            progress_tracker.publish(phase="starting", force=True, message="Job claimed by worker")
            progress_tracker.raise_if_cancel_requested(force=True)
            plugin = get_plugin_registry().get_by_connector_type(connector.connector_type)
            pre_removed_documents = plugin.remove_non_retrievable_documents(
                repository=self.repository,
                connector=connector,
            )
            manual_cursor_token = claimed_job.cursor_token
            full_sync = bool(claimed_job.stats_json.get("full_sync"))
            sync_context = plugin.prepare_sync_context(
                connector=connector,
                stats_json=progress_tracker.job_stats,
                manual_cursor_token=manual_cursor_token,
                full_sync=full_sync,
            )
            scoped_connector = sync_context.scoped_connector
            is_scoped_sync = sync_context.is_scoped_sync
            target_scope_id = sync_context.target_scope_id
            fetch_runner = SyncFetchRunner(
                fetcher=self.fetcher,
                process_payload_batch=self._process_payload_batch,
                progress_tracker=progress_tracker,
                batch_state=batch_state,
            )

            if sync_context.use_partitioned_runs:
                partition_execution_plans = cast(
                    list[PartitionSyncPlan],
                    plugin.build_partition_execution_plans(
                        connector=connector,
                        sync_context=sync_context,
                    ),
                )
                logger.info(
                    "worker_partition_plan_started job_id=%s connector_id=%s partition_count=%s target_scope_id=%s",
                    claimed_job.id,
                    claimed_job.connector_id,
                    len(partition_execution_plans),
                    target_scope_id,
                )
                fetch_seconds = 0.0
                partition_run_results: list[PartitionSyncResult] = []
                cursor_token_used_by_partition: dict[str, str | None] = {}
                cursor_state_used_by_partition: dict[str, dict[str, object] | None] = {}
                for partition_plan in partition_execution_plans:
                    partition_fetch_result, partition_fetch_seconds, retained_external_ids = fetch_runner.execute(
                        fetch_connector=partition_plan.scoped_connector,
                        persist_connector=connector,
                        cursor_token_value=partition_plan.cursor_token,
                        cursor_state_value=partition_plan.cursor_state,
                        progress_suffix=partition_plan.progress_label,
                    )
                    fetch_seconds += partition_fetch_seconds
                    cursor_token_used_by_partition[partition_plan.partition_id] = partition_plan.cursor_token
                    cursor_state_used_by_partition[partition_plan.partition_id] = partition_plan.cursor_state
                    partition_run_results.append(
                        PartitionSyncResult(
                            plan=partition_plan,
                            fetch_result=partition_fetch_result,
                            retained_external_ids=retained_external_ids,
                        )
                    )
                logger.info(
                    "worker_partition_plan_completed job_id=%s connector_id=%s partition_count=%s batches=%s documents=%s chunks=%s",
                    claimed_job.id,
                    claimed_job.connector_id,
                    len(partition_run_results),
                    batch_state.batch_count,
                    batch_state.document_count,
                    batch_state.chunk_count,
                )
                progress_tracker.raise_if_cancel_requested(force=True, message="Sync stopped before cleanup")
                cleanup_started_at = monotonic()
                removed_document_count, legacy_cursor_token, sync_state_metadata, aggregated_fetch_stats = plugin.finalize_partitioned_sync(
                    repository=self.repository,
                    connector=connector,
                    sync_context=sync_context,
                    partition_run_results=partition_run_results,
                    batch_state=batch_state,
                    pre_removed_documents=pre_removed_documents,
                )
                cleanup_seconds = monotonic() - cleanup_started_at
                self.repository.update_connector_status(
                    connector_id=connector.id,
                    status="active",
                )
                self.repository.update_connector_sync_state(
                    connector_id=connector.id,
                    cursor_token=legacy_cursor_token,
                    metadata_json=sync_state_metadata,
                )
                stage_timings = {
                    "fetch": fetch_seconds,
                    "normalize": batch_state.normalize_seconds,
                    "embedding": batch_state.embed_seconds,
                    "db_write": batch_state.db_write_seconds,
                    "cleanup": cleanup_seconds,
                }
                bottleneck_stage, bottleneck_seconds = select_bottleneck(stage_timings)
                stats_json = {
                    **progress_tracker.job_stats,
                    **aggregated_fetch_stats,
                    "cursor_token_used": cursor_token_used_by_partition,
                    "cursor_state_used": cursor_state_used_by_partition,
                    "full_sync": full_sync,
                    "cursor_token_persisted": None if is_scoped_sync else sync_state_metadata["cursor_token"],
                    "cursor_state_persisted": None if is_scoped_sync else sync_state_metadata.get("source_cursor"),
                    "document_count": batch_state.document_count,
                    "chunk_count": batch_state.chunk_count,
                    "processed_batch_count": batch_state.batch_count,
                    "removed_document_count": removed_document_count,
                    "is_complete_snapshot": all(
                        bool(partition_run.fetch_result.is_complete_snapshot) for partition_run in partition_run_results
                    ),
                    "scoped_sync": is_scoped_sync,
                    "partition_runs": {
                        partition_run.plan.partition_id: {
                            "cursor_token_used": partition_run.plan.cursor_token,
                            "cursor_state_used": partition_run.plan.cursor_state,
                            "cursor_token_persisted": partition_run.fetch_result.next_cursor,
                            "cursor_state_persisted": partition_run.fetch_result.next_cursor_state,
                            "is_complete_snapshot": partition_run.fetch_result.is_complete_snapshot,
                            "stats": partition_run.fetch_result.stats,
                            "metadata": dict(partition_run.plan.metadata),
                        }
                        for partition_run in partition_run_results
                    },
                    "completed_at": _utcnow().isoformat(),
                    "timings_seconds": round_timing_map(stage_timings),
                    "bottleneck_stage": bottleneck_stage,
                    "bottleneck_seconds": round_timing(bottleneck_seconds),
                    "progress": {
                        "phase": "completed",
                        "document_count": batch_state.document_count,
                        "chunk_count": batch_state.chunk_count,
                        "processed_batch_count": batch_state.batch_count,
                        "payload_count": batch_state.payload_count,
                        "message": "Sync completed",
                    },
                    "last_progress_at": _utcnow().isoformat(),
                }
                self.repository.finalize_job(
                    job_id=claimed_job.id,
                    status="succeeded",
                    stats_json=stats_json,
                )
                self.repository.record_audit_event(
                    event_name="sync.completed",
                    severity="info",
                    target_type="sync_job",
                    target_id=str(claimed_job.id),
                    request_id=request_id,
                    metadata_json=stats_json,
                )
                logger.info(
                    "worker_completed_job job_id=%s connector_id=%s connector_type=%s documents=%s chunks=%s removed_documents=%s",
                    claimed_job.id,
                    claimed_job.connector_id,
                    connector.connector_type,
                    batch_state.document_count,
                    batch_state.chunk_count,
                    removed_document_count,
                )
                return SyncRunSummary(
                    job_id=str(claimed_job.id),
                    connector_id=str(claimed_job.connector_id),
                    connector_type=connector.connector_type,
                    status="succeeded",
                    document_count=batch_state.document_count,
                    chunk_count=batch_state.chunk_count,
                    fetch_seconds=fetch_seconds,
                    normalize_seconds=batch_state.normalize_seconds,
                    embed_seconds=batch_state.embed_seconds,
                    db_write_seconds=batch_state.db_write_seconds,
                    cleanup_seconds=cleanup_seconds,
                    bottleneck_stage=bottleneck_stage,
                    bottleneck_seconds=bottleneck_seconds,
                )
            stored_cursor_token = (
                None
                if manual_cursor_token or full_sync or is_scoped_sync
                else _read_stored_cursor_token(connector)
            )
            cursor_state = (
                None
                if manual_cursor_token or full_sync or is_scoped_sync
                else _read_stored_cursor_state(connector)
            )
            cursor_token = manual_cursor_token or (
                stored_cursor_token if cursor_state is None else None
            )
            logger.info(
                "worker_job_fetch_started job_id=%s connector_id=%s connector_type=%s manual_cursor=%s full_sync=%s target_scope_id=%s stored_cursor_token=%s has_cursor_state=%s streaming_enabled=%s",
                claimed_job.id,
                claimed_job.connector_id,
                connector.connector_type,
                manual_cursor_token is not None,
                full_sync,
                target_scope_id,
                stored_cursor_token is not None,
                cursor_state is not None,
                True,
            )
            fetch_result, fetch_seconds, _ = fetch_runner.execute(
                fetch_connector=scoped_connector,
                persist_connector=connector,
                cursor_token_value=cursor_token,
                cursor_state_value=cursor_state,
            )
            logger.info(
                "worker_job_fetch_completed job_id=%s connector_id=%s connector_type=%s payloads=%s removed_external_ids=%s is_complete_snapshot=%s next_cursor_present=%s next_cursor_state_kind=%s fetch_stats=%s",
                claimed_job.id,
                claimed_job.connector_id,
                connector.connector_type,
                batch_state.payload_count,
                len(fetch_result.removed_external_ids),
                fetch_result.is_complete_snapshot,
                fetch_result.next_cursor is not None,
                _read_cursor_state_kind(fetch_result.next_cursor_state),
                fetch_result.stats,
            )
            logger.info(
                "worker_job_sync_completed job_id=%s connector_id=%s connector_type=%s payloads=%s batches=%s documents=%s chunks=%s",
                claimed_job.id,
                claimed_job.connector_id,
                connector.connector_type,
                batch_state.payload_count,
                batch_state.batch_count,
                batch_state.document_count,
                batch_state.chunk_count,
            )
            logger.info(
                "worker_job_persist_completed job_id=%s connector_id=%s connector_type=%s documents=%s chunks=%s batches=%s",
                claimed_job.id,
                claimed_job.connector_id,
                connector.connector_type,
                batch_state.document_count,
                batch_state.chunk_count,
                batch_state.batch_count,
            )
            progress_tracker.raise_if_cancel_requested(force=True, message="Sync stopped before cleanup")
            cleanup_started_at = monotonic()
            removed_documents = list(
                self.repository.mark_source_documents_deleted(
                    connector_id=connector.id,
                    external_ids=fetch_result.removed_external_ids,
                )
            )
            removed_documents.extend(pre_removed_documents)
            if fetch_result.is_complete_snapshot:
                if sync_context.preserve_snapshot_cleanup:
                    logger.info(
                        "worker_scoped_snapshot_preserved connector_id=%s job_id=%s target_scope_id=%s",
                        connector.id,
                        claimed_job.id,
                        target_scope_id,
                    )
                else:
                    removed_documents.extend(
                        self.repository.mark_missing_source_documents_deleted(
                            connector_id=connector.id,
                            retained_external_ids=sorted(batch_state.retained_external_ids),
                        )
                    )
            removed_document_count = len(removed_documents)
            cleanup_seconds = monotonic() - cleanup_started_at
            self.repository.update_connector_status(
                connector_id=connector.id,
                status="active",
            )
            if sync_context.preserve_global_sync_state:
                self.repository.update_connector_sync_state(
                    connector_id=connector.id,
                    cursor_token=fetch_result.next_cursor,
                    metadata_json={
                        "last_synced_at": _utcnow().isoformat(),
                        "document_count": batch_state.document_count,
                        "chunk_count": batch_state.chunk_count,
                        "removed_document_count": removed_document_count,
                        "last_sync_mode": "full_snapshot" if fetch_result.is_complete_snapshot else "incremental",
                        "source_cursor": fetch_result.next_cursor_state,
                    },
                )
            stage_timings = {
                "fetch": fetch_seconds,
                "normalize": batch_state.normalize_seconds,
                "embedding": batch_state.embed_seconds,
                "db_write": batch_state.db_write_seconds,
                "cleanup": cleanup_seconds,
            }
            bottleneck_stage, bottleneck_seconds = select_bottleneck(stage_timings)
            stats_json = {
                **progress_tracker.job_stats,
                **fetch_result.stats,
                "cursor_token_used": manual_cursor_token or stored_cursor_token,
                "cursor_state_used": cursor_state,
                "full_sync": full_sync,
                "cursor_token_persisted": None if is_scoped_sync else fetch_result.next_cursor,
                "cursor_state_persisted": None if is_scoped_sync else fetch_result.next_cursor_state,
                "document_count": batch_state.document_count,
                "chunk_count": batch_state.chunk_count,
                "processed_batch_count": batch_state.batch_count,
                "removed_document_count": removed_document_count,
                "is_complete_snapshot": fetch_result.is_complete_snapshot,
                "scoped_sync": is_scoped_sync,
                "completed_at": _utcnow().isoformat(),
                "timings_seconds": round_timing_map(stage_timings),
                "bottleneck_stage": bottleneck_stage,
                "bottleneck_seconds": round_timing(bottleneck_seconds),
                "progress": {
                    "phase": "completed",
                    "document_count": batch_state.document_count,
                    "chunk_count": batch_state.chunk_count,
                    "processed_batch_count": batch_state.batch_count,
                    "payload_count": batch_state.payload_count,
                    "message": "Sync completed",
                },
                "last_progress_at": _utcnow().isoformat(),
            }
            self.repository.finalize_job(
                job_id=claimed_job.id,
                status="succeeded",
                stats_json=stats_json,
            )
            self.repository.record_audit_event(
                event_name="sync.completed",
                severity="info",
                target_type="sync_job",
                target_id=str(claimed_job.id),
                request_id=request_id,
                metadata_json=stats_json,
            )
            logger.info(
                "worker_completed_job job_id=%s connector_id=%s connector_type=%s documents=%s chunks=%s removed_documents=%s",
                claimed_job.id,
                claimed_job.connector_id,
                connector.connector_type,
                batch_state.document_count,
                batch_state.chunk_count,
                removed_document_count,
            )
            return SyncRunSummary(
                job_id=str(claimed_job.id),
                connector_id=str(claimed_job.connector_id),
                connector_type=connector.connector_type,
                status="succeeded",
                document_count=batch_state.document_count,
                chunk_count=batch_state.chunk_count,
                fetch_seconds=fetch_seconds,
                normalize_seconds=batch_state.normalize_seconds,
                embed_seconds=batch_state.embed_seconds,
                db_write_seconds=batch_state.db_write_seconds,
                cleanup_seconds=cleanup_seconds,
                bottleneck_stage=bottleneck_stage,
                bottleneck_seconds=bottleneck_seconds,
            )
        except SyncJobCancelled as exc:
            cancel_timestamp = _utcnow().isoformat()
            cancelled_stats = {
                **progress_tracker.job_stats,
                "cancelled_at": cancel_timestamp,
                "progress": {
                    "phase": "cancelled",
                    "document_count": batch_state.document_count,
                    "chunk_count": batch_state.chunk_count,
                    "processed_batch_count": batch_state.batch_count,
                    "payload_count": batch_state.payload_count,
                    "message": str(exc),
                },
                "last_progress_at": cancel_timestamp,
            }
            self.repository.finalize_job(
                job_id=claimed_job.id,
                status="cancelled",
                stats_json=cancelled_stats,
                error_message=None,
            )
            self.repository.record_audit_event(
                event_name="sync.cancelled",
                severity="info",
                target_type="sync_job",
                target_id=str(claimed_job.id),
                request_id=request_id,
                metadata_json={
                    "connector_id": str(claimed_job.connector_id),
                    "document_count": batch_state.document_count,
                    "chunk_count": batch_state.chunk_count,
                    "reason": str(exc),
                },
            )
            logger.info(
                "worker_cancelled_job job_id=%s connector_id=%s connector_type=%s reason=%s",
                claimed_job.id,
                claimed_job.connector_id,
                connector.connector_type,
                exc,
            )
            return SyncRunSummary(
                job_id=str(claimed_job.id),
                connector_id=str(claimed_job.connector_id),
                connector_type=connector.connector_type,
                status="cancelled",
                document_count=batch_state.document_count,
                chunk_count=batch_state.chunk_count,
            )
        except Exception as exc:
            self.repository.update_connector_status(
                connector_id=connector.id,
                status="error",
            )
            error_stats = {
                **progress_tracker.job_stats,
                "failed_at": _utcnow().isoformat(),
                "progress": {
                    "phase": "failed",
                    "document_count": batch_state.document_count,
                    "chunk_count": batch_state.chunk_count,
                    "processed_batch_count": batch_state.batch_count,
                    "payload_count": batch_state.payload_count,
                    "message": str(exc),
                },
                "last_progress_at": _utcnow().isoformat(),
            }
            self.repository.finalize_job(
                job_id=claimed_job.id,
                status="failed",
                stats_json=error_stats,
                error_message=str(exc),
            )
            self.repository.record_audit_event(
                event_name="sync.failed",
                severity="error",
                target_type="sync_job",
                target_id=str(claimed_job.id),
                request_id=request_id,
                metadata_json={"error": str(exc)},
            )
            logger.exception(
                "worker_failed_job job_id=%s connector_id=%s connector_type=%s",
                claimed_job.id,
                claimed_job.connector_id,
                connector.connector_type,
            )
            return SyncRunSummary(
                job_id=str(claimed_job.id),
                connector_id=str(claimed_job.connector_id),
                connector_type=connector.connector_type,
                status="failed",
                document_count=0,
                chunk_count=0,
            )

    def _persist_result(
        self,
        *,
        connector: ConnectorRecord,
        result: ConnectorSyncExecutionResult,
    ) -> tuple[float, float]:
        from data_genie_plugin_base.worker_runtime import get_plugin_registry

        plugin = get_plugin_registry().get_by_connector_type(connector.connector_type)
        embedded_chunks, embed_seconds = self._embed_chunks(result.chunks)
        db_write_started_at = monotonic()
        chunks_by_source_id: dict[str, list] = {}
        for chunk in embedded_chunks:
            chunks_by_source_id.setdefault(chunk.source_document_id, []).append(chunk)

        for document in result.normalized_documents:
            checksum = hashlib.sha256(document.text.encode("utf-8")).hexdigest()
            persisted = self.repository.upsert_source_document(
                connector_id=connector.id,
                document=document,
                checksum=checksum,
                merge_metadata=plugin.merge_document_metadata,
            )
            self.repository.replace_document_chunks(
                document_id=persisted.id,
                chunks=chunks_by_source_id.get(document.source_document_id, []),
            )
        return embed_seconds, monotonic() - db_write_started_at

    def _process_payload_batch(
        self,
        *,
        connector: ConnectorRecord,
        connector_type: ConnectorType,
        payloads: tuple[dict[str, object], ...],
        batch_state: BatchProcessingState,
    ) -> set[str]:
        if not payloads:
            return set()

        normalize_started_at = monotonic()
        result = execute_connector_sync(
            connector_type,
            list(payloads),
            chunking_config=_read_chunking_config(connector),
        )
        batch_state.normalize_seconds += monotonic() - normalize_started_at
        embed_seconds, db_write_seconds = self._persist_result(connector=connector, result=result)
        batch_state.embed_seconds += embed_seconds
        batch_state.db_write_seconds += db_write_seconds
        batch_state.payload_count += len(payloads)
        batch_state.batch_count += 1
        batch_state.document_count += result.document_count
        batch_state.chunk_count += result.chunk_count
        retained_external_ids: set[str] = set()
        for document in result.normalized_documents:
            batch_state.retained_external_ids.add(document.external_id)
            retained_external_ids.add(document.external_id)
        return retained_external_ids

    def _embed_chunks(self, chunks: tuple) -> tuple[tuple, float]:
        if not chunks:
            return chunks, 0.0

        embedding_started_at = monotonic()
        try:
            embeddings = self.embedding_provider.embed_texts([chunk.content for chunk in chunks])
        except Exception as exc:
            logger.error(
                "worker_embedding_failed_aborting chunk_count=%s model=%s error=%s",
                len(chunks),
                self.embedding_provider.model_id,
                exc,
            )
            raise EmbeddingSyncFailed(
                f"Embedding generation failed for {len(chunks)} chunks using model "
                f"{self.embedding_provider.model_id}: {exc}"
            ) from exc
        embedding_seconds = monotonic() - embedding_started_at
        if len(embeddings) != len(chunks):
            raise RuntimeError("Embedding provider returned an unexpected number of embeddings.")

        return (
            tuple(
                replace(
                    chunk,
                    embedding=tuple(float(value) for value in embedding),
                    embedding_model=self.embedding_provider.model_id,
                )
                for chunk, embedding in zip(chunks, embeddings, strict=True)
            )
            ,
            embedding_seconds,
        )


def build_default_sync_processor() -> SyncProcessor:
    return SyncProcessor(repository=cast(SyncRepository, SqlSyncRepository()))


def _read_stored_cursor_token(connector: ConnectorRecord) -> str | None:
    sync_state = connector.config_json.get("sync_state")
    if not isinstance(sync_state, dict):
        return None
    cursor_token = sync_state.get("cursor_token")
    return cursor_token if isinstance(cursor_token, str) and cursor_token.strip() else None


def _read_stored_cursor_state(connector: ConnectorRecord) -> dict[str, object] | None:
    sync_state = connector.config_json.get("sync_state")
    if not isinstance(sync_state, dict):
        return None
    source_cursor = sync_state.get("source_cursor")
    return dict(source_cursor) if isinstance(source_cursor, dict) else None


def _read_cursor_state_kind(cursor_state: dict[str, object] | None) -> str | None:
    if not isinstance(cursor_state, dict):
        return None
    kind = cursor_state.get("kind")
    return kind if isinstance(kind, str) and kind.strip() else None


def _read_chunking_config(connector: ConnectorRecord) -> dict[str, object] | None:
    raw_value = connector.config_json.get("chunking")
    return dict(raw_value) if isinstance(raw_value, dict) else None
