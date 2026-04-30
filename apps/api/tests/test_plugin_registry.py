from __future__ import annotations

import pytest

from data_genie_plugin_base import ConnectorType
from data_genie_plugin_base.api_runtime.types import (
    PluginAuthDescriptor,
    PluginMetadata,
    PluginToolDefinitionSpec,
)
from data_genie_plugin_base.api_runtime.loader import load_plugin_registry
from data_genie_plugin_base.api_runtime.registry import PluginRegistry


def test_plugin_registry_loads_jira_and_google_drive() -> None:
    registry = load_plugin_registry()

    plugin_ids = {plugin.plugin_id for plugin in registry.list_plugins()}

    assert plugin_ids == {"jira", "google_drive"}
    assert registry.get_by_id("jira").metadata.auth.kind == "oauth"
    assert registry.get_by_id("google_drive").metadata.resources[0].key == "folders"


def test_plugin_registry_rejects_duplicate_plugin_ids() -> None:
    registry = PluginRegistry()
    plugin = load_plugin_registry().get_by_id("jira")

    registry.register(plugin)

    with pytest.raises(ValueError, match="Duplicate plugin id"):
        registry.register(plugin)


def test_plugin_registry_rejects_duplicate_tool_names_across_plugins() -> None:
    class DummyPlugin:
        metadata = PluginMetadata(
            plugin_id="dummy-drive",
            connector_type="google_drive",
            label="Dummy Drive",
            supports_rag=True,
            supports_mcp_actions=False,
            status="active",
            auth=PluginAuthDescriptor(kind="none"),
        )

        @property
        def connector_type(self) -> ConnectorType:
            return self.metadata.connector_type

        @property
        def plugin_id(self) -> str:
            return self.metadata.plugin_id

        def normalize_config(self, config_json: dict[str, object]) -> dict[str, object]:
            return config_json

        def validate_config(self, config_json: dict[str, object]) -> None:
            del config_json

        def prepare_config_update(
            self,
            *,
            current_config_json: dict[str, object] | None,
            next_config_json: dict[str, object],
        ) -> dict[str, object]:
            del current_config_json
            return next_config_json

        def after_credential_upsert(self, *, service, connector, credential, actor_email=None) -> None:
            del service, connector, credential, actor_email

        def get_tool_definitions(self) -> tuple[PluginToolDefinitionSpec, ...]:
            return (
                PluginToolDefinitionSpec(
                    name="jira_search_issues",
                    kind="search",
                    description="Conflicting tool name.",
                    parameters={},
                ),
            )

    registry = PluginRegistry()
    registry.register(load_plugin_registry().get_by_id("jira"))

    with pytest.raises(ValueError, match="Duplicate plugin tool definition name across plugins"):
        registry.register(DummyPlugin())
