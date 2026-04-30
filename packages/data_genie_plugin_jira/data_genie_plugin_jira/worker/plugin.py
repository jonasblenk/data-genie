from __future__ import annotations

from typing import cast

from app.connectors.common import ConnectorFetcher, ConnectorRequestContext
from app.config import get_settings
from data_genie_plugin_base import ConnectorType
from data_genie_plugin_jira.worker.fetcher import JiraConnectorFetcher
from data_genie_plugin_jira.worker.normalize import normalize_jira_issue
from data_genie_plugin_jira.worker.oauth import JIRA_REFRESH_TOKEN_CREDENTIAL_KIND, refresh_jira_access_token
from data_genie_plugin_base import ConnectorSyncPlan
from data_genie_plugin_base.worker_runtime.base import PartitionSyncPlan, PartitionSyncResult, WorkerPluginDefaultsMixin, WorkerSyncContext


class JiraWorkerPlugin(WorkerPluginDefaultsMixin):
    @property
    def connector_type(self) -> ConnectorType:
        return "jira"

    @property
    def plugin_id(self) -> str:
        return "jira"

    def build_sync_plan(self) -> ConnectorSyncPlan:
        return ConnectorSyncPlan(
            connector_type="jira",
            supports_mcp_actions=True,
            steps=(
                "load connector config",
                "fetch project and issue deltas",
                "normalize issues and comments",
                "persist raw artifacts",
                "emit ingestion candidates",
            ),
        )

    def normalize_payloads(self, payloads: list[dict[str, object]]):
        return [normalize_jira_issue(payload) for payload in payloads]

    def build_fetcher(self, runtime: ConnectorRequestContext) -> ConnectorFetcher:
        return cast(ConnectorFetcher, JiraConnectorFetcher(runtime))

    def resolve_access_token(self, *, runtime, connector, credential_value: str) -> str:
        if connector.credential_auth_kind != JIRA_REFRESH_TOKEN_CREDENTIAL_KIND:
            return credential_value
        token_bundle = refresh_jira_access_token(settings=get_settings(), refresh_token=credential_value)
        if (
            runtime.persist_connector_credential is not None
            and token_bundle.refresh_token
            and token_bundle.refresh_token != credential_value
        ):
            runtime.persist_connector_credential(connector, token_bundle.refresh_token)
        return token_bundle.access_token

    def remove_non_retrievable_documents(self, *, repository, connector) -> tuple:
        del repository, connector
        return ()

    def prepare_sync_context(self, *, connector, stats_json: dict[str, object], manual_cursor_token: str | None, full_sync: bool) -> WorkerSyncContext:
        del stats_json, manual_cursor_token, full_sync
        return WorkerSyncContext(scoped_connector=connector)

    def build_partition_execution_plans(self, *, connector, sync_context: WorkerSyncContext) -> list[PartitionSyncPlan]:
        del connector, sync_context
        return []

    def finalize_partitioned_sync(
        self,
        *,
        repository,
        connector,
        sync_context: WorkerSyncContext,
        partition_run_results: list[PartitionSyncResult],
        batch_state,
        pre_removed_documents: tuple,
    ) -> tuple[int, str | None, dict[str, object], dict[str, object]]:
        del repository, connector, sync_context, partition_run_results, batch_state, pre_removed_documents
        raise ValueError("Jira does not support partitioned sync finalization.")


plugin = JiraWorkerPlugin()

__all__ = ["JiraWorkerPlugin", "plugin"]
