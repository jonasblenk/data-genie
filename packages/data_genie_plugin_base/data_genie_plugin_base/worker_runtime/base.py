from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol

from data_genie_plugin_base import ConnectorType, ConnectorSyncPlan, NormalizedSourceDocument

if TYPE_CHECKING:
    from app.connectors.common import ConnectorFetcher, ConnectorRequestContext
    from app.connectors.common import FetchResult
    from app.repository import ConnectorRecord


@dataclass(frozen=True, slots=True)
class WorkerSyncContext:
    scoped_connector: "ConnectorRecord"
    target_scope_id: str | None = None
    is_scoped_sync: bool = False
    use_partitioned_runs: bool = False
    preserve_global_sync_state: bool = True
    preserve_snapshot_cleanup: bool = False


@dataclass(frozen=True, slots=True)
class PartitionSyncPlan:
    partition_id: str
    scoped_connector: "ConnectorRecord"
    cursor_token: str | None = None
    cursor_state: dict[str, object] | None = None
    progress_label: str | None = None
    metadata: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class PartitionSyncResult:
    plan: PartitionSyncPlan
    fetch_result: "FetchResult"
    retained_external_ids: set[str]


class WorkerPluginDefaultsMixin:
    def format_chunk_content(
        self,
        *,
        title: str,
        path_text: str | None,
        body: str,
    ) -> str:
        del title, path_text
        return body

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
        return merged


class WorkerPlugin(Protocol):
    @property
    def connector_type(self) -> ConnectorType:
        ...

    @property
    def plugin_id(self) -> str:
        ...

    def build_sync_plan(self) -> ConnectorSyncPlan:
        ...

    def normalize_payloads(self, payloads: list[dict[str, object]]) -> list[NormalizedSourceDocument]:
        ...

    def build_fetcher(self, runtime: "ConnectorRequestContext") -> "ConnectorFetcher":
        ...

    def resolve_access_token(
        self,
        *,
        runtime: "ConnectorRequestContext",
        connector: "ConnectorRecord",
        credential_value: str,
    ) -> str:
        ...

    def remove_non_retrievable_documents(self, *, repository: Any, connector: "ConnectorRecord") -> tuple:
        ...

    def prepare_sync_context(
        self,
        *,
        connector: "ConnectorRecord",
        stats_json: dict[str, object],
        manual_cursor_token: str | None,
        full_sync: bool,
    ) -> WorkerSyncContext:
        ...

    def build_partition_execution_plans(
        self,
        *,
        connector: "ConnectorRecord",
        sync_context: WorkerSyncContext,
    ) -> list[PartitionSyncPlan]:
        ...

    def finalize_partitioned_sync(
        self,
        *,
        repository: Any,
        connector: "ConnectorRecord",
        sync_context: WorkerSyncContext,
        partition_run_results: list[PartitionSyncResult],
        batch_state: Any,
        pre_removed_documents: tuple,
    ) -> tuple[int, str | None, dict[str, object], dict[str, object]]:
        ...

    def format_chunk_content(
        self,
        *,
        title: str,
        path_text: str | None,
        body: str,
    ) -> str:
        return body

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
        return merged
