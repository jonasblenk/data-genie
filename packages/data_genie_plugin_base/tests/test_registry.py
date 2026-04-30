from data_genie_plugin_base.api_runtime.registry import PluginRegistry
from data_genie_plugin_base.api_runtime.types import PluginAuthDescriptor, PluginMetadata
from data_genie_plugin_base.worker_runtime.registry import WorkerPluginRegistry


def test_api_registry_rejects_duplicate_plugin_ids() -> None:
    registry = PluginRegistry()

    class FakePlugin:
        metadata = PluginMetadata(
            plugin_id="fake",
            connector_type="google_drive",
            label="Fake",
            supports_rag=True,
            supports_mcp_actions=False,
            status="active",
            supported_auth_kinds=(),
            config_fields=(),
            auth=PluginAuthDescriptor(kind="none", connect_label=None, reconnect_label=None, connect_after_create=False),
            actions=(),
            resources=(),
            extra={},
        )
        connector_type = "google_drive"
        plugin_id = "fake"

        def normalize_config(self, config_json):
            return config_json

        def validate_config(self, config_json):
            pass

        def prepare_config_update(self, *, current_config_json, next_config_json):
            return next_config_json

        def after_credential_upsert(self, *, service, connector, credential, actor_email=None):
            pass

        def get_tool_definitions(self):
            return []

    fake = FakePlugin()
    registry.register(fake)

    try:
        registry.register(fake)
        raise AssertionError("Expected ValueError")
    except ValueError as exc:
        assert "duplicate" in str(exc).lower() and "plugin id" in str(exc).lower()


def test_worker_registry_rejects_duplicate_plugin_ids() -> None:
    registry = WorkerPluginRegistry()

    class FakePlugin:
        connector_type = "google_drive"
        plugin_id = "fake"

        def build_sync_plan(self):
            raise NotImplementedError

        def normalize_payloads(self, payloads):
            return []

        def build_fetcher(self, runtime):
            raise NotImplementedError

        def resolve_access_token(self, *, runtime, connector, credential_value):
            return credential_value

        def remove_non_retrievable_documents(self, *, repository, connector):
            return ()

        def prepare_sync_context(self, *, connector, stats_json, manual_cursor_token, full_sync):
            raise NotImplementedError

        def build_partition_execution_plans(self, *, connector, sync_context):
            return []

        def finalize_partitioned_sync(self, *, repository, connector, sync_context, partition_run_results, batch_state, pre_removed_documents):
            raise NotImplementedError

        def format_chunk_content(self, *, title, path_text, body):
            return body

        def merge_document_metadata(self, *, existing_metadata, next_metadata):
            if not isinstance(existing_metadata, dict):
                return dict(next_metadata)
            merged = dict(existing_metadata)
            merged.update(next_metadata)
            return merged

    fake = FakePlugin()
    registry.register(fake)

    try:
        registry.register(fake)
        raise AssertionError("Expected ValueError")
    except ValueError as exc:
        assert "duplicate" in str(exc).lower() and "plugin id" in str(exc).lower()
