from __future__ import annotations

from datetime import UTC, datetime
import uuid
from typing import TYPE_CHECKING, Any, Callable, Iterable, Protocol, cast

from app.config import get_settings
from app.connectors.common import ConnectorFetcher, ConnectorRequestContext
from data_genie_plugin_base import ConnectorType
from data_genie_plugin_google_drive.worker.fetcher import GoogleDriveConnectorFetcher
from data_genie_shared.parsing import utcnow as _utcnow
from data_genie_plugin_google_drive.worker.normalize import (
    GOOGLE_DRIVE_FOLDER_MIME_TYPE,
    normalize_google_drive_file,
    should_persist_google_drive_payload,
)
from data_genie_plugin_google_drive.worker.oauth import GOOGLE_DRIVE_REFRESH_TOKEN_CREDENTIAL_KIND, refresh_google_drive_access_token
from data_genie_plugin_base import ConnectorSyncPlan
from data_genie_plugin_base.worker_runtime.base import PartitionSyncPlan, PartitionSyncResult, WorkerSyncContext

def _prune_google_drive_folder_from_metadata(
    *,
    metadata_json: dict[str, object] | None,
    folder_id: str,
) -> tuple[dict[str, object], bool]:
    metadata = dict(metadata_json or {})
    scoped_folder_ids = [
        scoped_folder_id
        for scoped_folder_id in _normalize_google_drive_folder_scope_ids(metadata.get("scoped_folder_ids"))
        if scoped_folder_id != folder_id
    ]
    if scoped_folder_ids:
        metadata["scoped_folder_ids"] = scoped_folder_ids
        metadata["primary_scope_folder_id"] = scoped_folder_ids[0]
        return metadata, False
    metadata["scoped_folder_ids"] = []
    metadata["primary_scope_folder_id"] = None
    return metadata, True


def _prune_google_drive_folder_documents(
    *,
    repository,
    connector_id: "uuid.UUID",
    folder_id: str,
    external_ids: Iterable[str] | None,
    should_prune: Callable[[dict[str, Any]], bool],
) -> tuple[Any, ...]:
    from app.repository import PersistedSourceDocument

    rows = repository.list_active_source_documents(
        connector_id=connector_id,
        external_ids=external_ids,
    )
    deleted_documents: list[Any] = []
    delete_external_ids: list[str] = []
    for row in rows:
        metadata_json = dict(row.get("metadata_json") or {})
        scoped_folder_ids = _normalize_google_drive_folder_scope_ids(metadata_json.get("scoped_folder_ids"))
        if folder_id not in scoped_folder_ids or not should_prune(row):
            continue
        next_metadata_json, should_delete = _prune_google_drive_folder_from_metadata(
            metadata_json=metadata_json,
            folder_id=folder_id,
        )
        if should_delete:
            delete_external_ids.append(row["external_id"])
            deleted_documents.append(
                PersistedSourceDocument(
                    id=row["id"],
                    connector_id=connector_id,
                    external_id=row["external_id"],
                    title=row["title"],
                    status="deleted",
                    source_url=row.get("source_url"),
                    mime_type=row.get("mime_type"),
                    metadata_json=next_metadata_json,
                )
            )
            continue
        repository.update_source_document_metadata(
            document_id=row["id"],
            metadata_json=next_metadata_json,
        )
    if delete_external_ids:
        repository.mark_source_documents_deleted(
            connector_id=connector_id,
            external_ids=delete_external_ids,
        )
    return tuple(deleted_documents)


def _normalize_google_drive_folder_scope_ids(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    folder_ids: list[str] = []
    seen: set[str] = set()
    for entry in value:
        if not isinstance(entry, str):
            continue
        normalized = entry.strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        folder_ids.append(normalized)
    return folder_ids


if TYPE_CHECKING:
    from app.repository import ConnectorRecord


class BatchStateLike(Protocol):
    document_count: int
    chunk_count: int


class GoogleDriveWorkerPlugin:
    @property
    def connector_type(self) -> ConnectorType:
        return "google_drive"

    @property
    def plugin_id(self) -> str:
        return "google_drive"

    def build_sync_plan(self) -> ConnectorSyncPlan:
        return ConnectorSyncPlan(
            connector_type="google_drive",
            supports_mcp_actions=False,
            steps=(
                "load connector config",
                "fetch drive and file deltas",
                "normalize documents and permissions",
                "persist raw artifacts",
                "emit ingestion candidates",
            ),
        )

    def normalize_payloads(self, payloads: list[dict[str, object]]):
        return [
            normalize_google_drive_file(payload)
            for payload in payloads
            if should_persist_google_drive_payload(payload)
        ]

    def build_fetcher(self, runtime: ConnectorRequestContext) -> ConnectorFetcher:
        return cast(ConnectorFetcher, GoogleDriveConnectorFetcher(runtime))

    def resolve_access_token(self, *, runtime, connector, credential_value: str) -> str:
        if connector.credential_auth_kind != GOOGLE_DRIVE_REFRESH_TOKEN_CREDENTIAL_KIND:
            return credential_value
        token_bundle = refresh_google_drive_access_token(
            settings=get_settings(),
            refresh_token=credential_value,
        )
        if (
            runtime.persist_connector_credential is not None
            and token_bundle.refresh_token
            and token_bundle.refresh_token != credential_value
        ):
            runtime.persist_connector_credential(connector, token_bundle.refresh_token)
        return token_bundle.access_token

    def remove_non_retrievable_documents(self, *, repository, connector) -> tuple:
        return repository.mark_source_documents_deleted_by_mime_type(
            connector_id=connector.id,
            mime_types=(GOOGLE_DRIVE_FOLDER_MIME_TYPE,),
        )

    def prepare_sync_context(
        self,
        *,
        connector: "ConnectorRecord",
        stats_json: dict[str, object],
        manual_cursor_token: str | None,
        full_sync: bool,
    ) -> WorkerSyncContext:
        target_folder_id = _read_google_drive_target_folder_id(stats_json=stats_json)
        scoped_connector = _scope_google_drive_connector_to_folder(
            connector=connector,
            folder_id=target_folder_id,
        )
        is_scoped_sync = scoped_connector is not connector
        configured_folder_ids = _read_google_drive_configured_folder_ids(connector)
        use_partitioned_runs = (
            manual_cursor_token is None
            and not full_sync
            and bool(configured_folder_ids)
            and (target_folder_id is not None or _has_google_drive_folder_cursor_state(connector))
        )
        return WorkerSyncContext(
            scoped_connector=scoped_connector,
            target_scope_id=target_folder_id,
            is_scoped_sync=is_scoped_sync,
            use_partitioned_runs=use_partitioned_runs,
            preserve_global_sync_state=not is_scoped_sync,
            preserve_snapshot_cleanup=is_scoped_sync,
        )

    def build_partition_execution_plans(
        self,
        *,
        connector: "ConnectorRecord",
        sync_context: WorkerSyncContext,
    ) -> list[PartitionSyncPlan]:
        if not sync_context.use_partitioned_runs:
            return []
        return _build_google_drive_folder_execution_plans(
            connector=connector,
            target_folder_id=sync_context.target_scope_id,
        )

    def format_chunk_content(
        self,
        *,
        title: str,
        path_text: str | None,
        body: str,
    ) -> str:
        normalized_body = body.strip()
        sections: list[str] = []
        document_prefix = f"Document: {title}"
        path_prefix = f"Path: {path_text}" if path_text else None

        if not normalized_body.startswith(document_prefix):
            sections.append(document_prefix)
        if path_prefix is not None and path_prefix not in normalized_body:
            sections.append(path_prefix)
        if normalized_body:
            sections.append(normalized_body)
        return "\n\n".join(sections).strip()

    def merge_document_metadata(
        self,
        *,
        existing_metadata: dict[str, object] | None,
        next_metadata: dict[str, object],
    ) -> dict[str, object]:
        if not isinstance(existing_metadata, dict):
            return dict(next_metadata)
        merged = dict(existing_metadata)
        merged.update(next_metadata)
        existing_ids = _normalize_google_drive_folder_scope_ids(existing_metadata.get("scoped_folder_ids"))
        next_ids = _normalize_google_drive_folder_scope_ids(next_metadata.get("scoped_folder_ids"))
        if existing_ids or next_ids:
            merged_ids = list(dict.fromkeys([*existing_ids, *next_ids]))
            merged["scoped_folder_ids"] = merged_ids
            merged["primary_scope_folder_id"] = merged_ids[0] if merged_ids else None
        return merged

    def finalize_partitioned_sync(
        self,
        *,
        repository,
        connector: "ConnectorRecord",
        sync_context: WorkerSyncContext,
        partition_run_results: list[PartitionSyncResult],
        batch_state,
        pre_removed_documents: tuple,
    ) -> tuple[int, str | None, dict[str, object], dict[str, object]]:
        removed_documents = list(pre_removed_documents)
        typed_folder_run_results = list(partition_run_results)
        typed_batch_state = cast(BatchStateLike, batch_state)
        for folder_run in typed_folder_run_results:
            folder_id = folder_run.plan.partition_id
            fetch_result = folder_run.fetch_result
            retained_external_ids = folder_run.retained_external_ids
            if fetch_result.removed_external_ids:
                removed_documents.extend(
                    _prune_google_drive_folder_documents(
                        repository=repository,
                        connector_id=connector.id,
                        folder_id=folder_id,
                        external_ids=fetch_result.removed_external_ids,
                        should_prune=lambda _row: True,
                    )
                )
            if fetch_result.is_complete_snapshot:
                removed_documents.extend(
                    _prune_google_drive_folder_documents(
                        repository=repository,
                        connector_id=connector.id,
                        folder_id=folder_id,
                        external_ids=None,
                        should_prune=lambda row: row["external_id"] not in retained_external_ids,
                    )
                )
        removed_document_count = len(removed_documents)
        legacy_cursor_token, sync_state_metadata = _build_google_drive_sync_state_update(
            connector=connector,
            folder_run_results=typed_folder_run_results,
            batch_state=typed_batch_state,
            removed_document_count=removed_document_count,
            is_targeted=sync_context.target_scope_id is not None,
        )
        aggregated_stats = _aggregate_google_drive_folder_run_stats(typed_folder_run_results)
        return removed_document_count, legacy_cursor_token, sync_state_metadata, aggregated_stats


def _read_google_drive_target_folder_id(*, stats_json: dict[str, object]) -> str | None:
    target_folder_id = stats_json.get("target_folder_id")
    if not isinstance(target_folder_id, str):
        return None
    normalized_target_folder_id = target_folder_id.strip()
    return normalized_target_folder_id or None


def _scope_google_drive_connector_to_folder(*, connector: "ConnectorRecord", folder_id: str | None) -> "ConnectorRecord":
    if folder_id is None:
        return connector
    return cast(
        "ConnectorRecord",
        connector.with_config_json(
            {
                **connector.config_json,
                "folder_ids": [folder_id],
            }
        ),
    )


def _read_google_drive_configured_folder_ids(connector: "ConnectorRecord") -> list[str]:
    raw_folder_ids = connector.config_json.get("folder_ids")
    if not isinstance(raw_folder_ids, list):
        return []
    folder_ids: list[str] = []
    seen: set[str] = set()
    for entry in raw_folder_ids:
        if not isinstance(entry, str):
            continue
        normalized_entry = entry.strip()
        if not normalized_entry or normalized_entry in seen:
            continue
        seen.add(normalized_entry)
        folder_ids.append(normalized_entry)
    return folder_ids


def _read_google_drive_folder_cursor_entries(connector: "ConnectorRecord") -> dict[str, dict[str, object]]:
    sync_state = connector.config_json.get("sync_state")
    if not isinstance(sync_state, dict):
        return {}
    google_drive_sync_state = sync_state.get("google_drive")
    if not isinstance(google_drive_sync_state, dict):
        return {}
    folder_cursors = google_drive_sync_state.get("folder_cursors")
    if not isinstance(folder_cursors, dict):
        return {}
    return {
        str(folder_id): dict(entry)
        for folder_id, entry in folder_cursors.items()
        if isinstance(folder_id, str) and isinstance(entry, dict)
    }


def _has_google_drive_folder_cursor_state(connector: "ConnectorRecord") -> bool:
    return bool(_read_google_drive_folder_cursor_entries(connector))


def _read_stored_cursor_token(connector: "ConnectorRecord") -> str | None:
    sync_state = connector.config_json.get("sync_state")
    if not isinstance(sync_state, dict):
        return None
    cursor_token = sync_state.get("cursor_token")
    return cursor_token if isinstance(cursor_token, str) and cursor_token.strip() else None


def _read_stored_cursor_state(connector: "ConnectorRecord") -> dict[str, object] | None:
    sync_state = connector.config_json.get("sync_state")
    if not isinstance(sync_state, dict):
        return None
    source_cursor = sync_state.get("source_cursor")
    return dict(source_cursor) if isinstance(source_cursor, dict) else None


def _read_google_drive_scope_version(connector: "ConnectorRecord") -> int:
    sync_state = connector.config_json.get("sync_state")
    if not isinstance(sync_state, dict):
        return 1
    google_drive_sync_state = sync_state.get("google_drive")
    if not isinstance(google_drive_sync_state, dict):
        return 1
    scope_version = google_drive_sync_state.get("scope_version")
    return scope_version if isinstance(scope_version, int) and scope_version > 0 else 1


def _build_google_drive_folder_execution_plans(*, connector: "ConnectorRecord", target_folder_id: str | None) -> list[PartitionSyncPlan]:
    configured_folder_ids = _read_google_drive_configured_folder_ids(connector)
    planned_folder_ids = [target_folder_id] if target_folder_id is not None else configured_folder_ids
    folder_cursor_entries = _read_google_drive_folder_cursor_entries(connector)
    legacy_cursor_token = _read_stored_cursor_token(connector)
    legacy_cursor_state = _read_stored_cursor_state(connector)
    sync_state = connector.config_json.get("sync_state")
    legacy_updated_at = (
        str(sync_state.get("last_synced_at"))
        if isinstance(sync_state, dict) and isinstance(sync_state.get("last_synced_at"), str)
        else None
    )
    plans: list[PartitionSyncPlan] = []
    for folder_id in planned_folder_ids:
        folder_entry = folder_cursor_entries.get(folder_id)
        folder_cursor_token = (
            str(folder_entry.get("cursor_token"))
            if isinstance(folder_entry, dict) and isinstance(folder_entry.get("cursor_token"), str)
            else None
        )
        raw_folder_cursor_state = folder_entry.get("source_cursor") if isinstance(folder_entry, dict) else None
        folder_cursor_state = dict(raw_folder_cursor_state) if isinstance(raw_folder_cursor_state, dict) else None
        folder_updated_at = (
            str(folder_entry.get("updated_at"))
            if isinstance(folder_entry, dict) and isinstance(folder_entry.get("updated_at"), str)
            else None
        )
        use_legacy_cursor = folder_cursor_state is None and _google_drive_legacy_cursor_matches_configured_scope(
            configured_folder_ids=configured_folder_ids,
            legacy_cursor_state=legacy_cursor_state,
            folder_id=folder_id,
        ) and _is_legacy_cursor_newer(folder_updated_at=folder_updated_at, legacy_updated_at=legacy_updated_at)
        cursor_token = folder_cursor_token
        cursor_state = folder_cursor_state
        if use_legacy_cursor:
            cursor_token = legacy_cursor_token
            cursor_state = _adapt_google_drive_cursor_state_to_folder(legacy_cursor_state, folder_id=folder_id)
        plans.append(
            PartitionSyncPlan(
                partition_id=folder_id,
                scoped_connector=_scope_google_drive_connector_to_folder(
                    connector=connector,
                    folder_id=folder_id,
                ),
                cursor_token=cursor_token if cursor_state is None else None,
                cursor_state=cursor_state,
                progress_label=f"folder {folder_id}",
                metadata={"scope_version": _read_google_drive_scope_version(connector)},
            )
        )
    return plans


def _google_drive_legacy_cursor_matches_configured_scope(
    *,
    configured_folder_ids: list[str],
    legacy_cursor_state: dict[str, object] | None,
    folder_id: str,
) -> bool:
    if not isinstance(legacy_cursor_state, dict):
        return False
    legacy_folder_ids = legacy_cursor_state.get("folder_ids")
    if not isinstance(legacy_folder_ids, list):
        return False
    normalized_legacy_folder_ids = [entry for entry in legacy_folder_ids if isinstance(entry, str) and entry.strip()]
    return sorted(normalized_legacy_folder_ids) == sorted(configured_folder_ids) and folder_id in normalized_legacy_folder_ids


def _is_legacy_cursor_newer(*, folder_updated_at: str | None, legacy_updated_at: str | None) -> bool:
    if legacy_updated_at is None:
        return False
    if folder_updated_at is None:
        return True
    try:
        return datetime.fromisoformat(legacy_updated_at) >= datetime.fromisoformat(folder_updated_at)
    except ValueError:
        return False


def _adapt_google_drive_cursor_state_to_folder(
    cursor_state: dict[str, object] | None,
    *,
    folder_id: str,
) -> dict[str, object] | None:
    if not isinstance(cursor_state, dict):
        return None
    next_cursor_state = dict(cursor_state)
    next_cursor_state["folder_ids"] = [folder_id]
    return next_cursor_state


def _build_google_drive_sync_state_update(
    *,
    connector: "ConnectorRecord",
    folder_run_results: list[PartitionSyncResult],
    batch_state: BatchStateLike,
    removed_document_count: int,
    is_targeted: bool,
) -> tuple[str | None, dict[str, object]]:
    existing_sync_state = connector.config_json.get("sync_state")
    next_sync_state = dict(existing_sync_state or {}) if isinstance(existing_sync_state, dict) else {}
    raw_google_drive_sync_state = next_sync_state.get("google_drive")
    google_drive_sync_state = dict(raw_google_drive_sync_state) if isinstance(raw_google_drive_sync_state, dict) else {}
    raw_folder_cursors = google_drive_sync_state.get("folder_cursors")
    folder_cursor_entries = dict(raw_folder_cursors) if isinstance(raw_folder_cursors, dict) else {}
    configured_folder_ids = _read_google_drive_configured_folder_ids(connector)
    scope_version = _read_google_drive_scope_version(connector)
    completed_at = _utcnow().isoformat()
    for folder_id in configured_folder_ids:
        folder_cursor_entries.setdefault(
            folder_id,
            {
                "cursor_token": None,
                "source_cursor": None,
                "updated_at": None,
                "last_sync_mode": "never",
                "origin": "none",
                "status": "needs_backfill",
                "scope_version": scope_version,
            },
        )
    for folder_run in folder_run_results:
        folder_id = folder_run.plan.partition_id
        fetch_result = folder_run.fetch_result
        folder_cursor_entries[folder_id] = {
            "cursor_token": fetch_result.next_cursor,
            "source_cursor": fetch_result.next_cursor_state,
            "updated_at": completed_at,
            "last_sync_mode": "full_snapshot" if fetch_result.is_complete_snapshot else "incremental",
            "origin": "folder_sync" if is_targeted else "connector_sync",
            "status": "ready",
            "scope_version": scope_version,
        }
    google_drive_sync_state["scope_version"] = scope_version
    google_drive_sync_state["folder_cursors"] = folder_cursor_entries
    next_sync_state["google_drive"] = google_drive_sync_state
    next_sync_state["last_synced_at"] = completed_at
    next_sync_state["document_count"] = batch_state.document_count
    next_sync_state["chunk_count"] = batch_state.chunk_count
    next_sync_state["removed_document_count"] = removed_document_count
    next_sync_state["last_sync_mode"] = _derive_google_drive_sync_mode(folder_run_results)
    legacy_cursor_token = _read_stored_cursor_token(connector)
    legacy_source_cursor = _read_stored_cursor_state(connector)
    if len(configured_folder_ids) == 1 and len(folder_run_results) == 1:
        fetch_result = folder_run_results[0].fetch_result
        legacy_cursor_token = fetch_result.next_cursor
        legacy_source_cursor = fetch_result.next_cursor_state
    next_sync_state["cursor_token"] = legacy_cursor_token
    next_sync_state["source_cursor"] = legacy_source_cursor
    return legacy_cursor_token, next_sync_state


def _derive_google_drive_sync_mode(folder_run_results: list[PartitionSyncResult]) -> str:
    if not folder_run_results:
        return "incremental"
    is_complete_snapshot_values = [bool(folder_run.fetch_result.is_complete_snapshot) for folder_run in folder_run_results]
    if all(is_complete_snapshot_values):
        return "full_snapshot"
    if any(is_complete_snapshot_values):
        return "mixed"
    return "incremental"


def _aggregate_google_drive_folder_run_stats(folder_run_results: list[PartitionSyncResult]) -> dict[str, object]:
    aggregated_numeric_stats: dict[str, int | float] = {}
    for folder_run in folder_run_results:
        fetch_result = folder_run.fetch_result
        for key, value in fetch_result.stats.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            existing_value = aggregated_numeric_stats.get(key, 0)
            aggregated_numeric_stats[key] = existing_value + value
    aggregated_stats: dict[str, object] = dict(aggregated_numeric_stats)
    aggregated_stats["folder_run_count"] = len(folder_run_results)
    aggregated_stats["cursor_strategy"] = _derive_google_drive_sync_mode(folder_run_results)
    return aggregated_stats


plugin = GoogleDriveWorkerPlugin()

__all__ = ["GoogleDriveWorkerPlugin", "plugin"]
