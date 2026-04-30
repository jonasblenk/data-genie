from __future__ import annotations

import pytest

from data_genie_plugin_base import ConnectorType
from data_genie_plugin_base.worker_runtime.loader import load_plugin_registry
from data_genie_plugin_base.worker_runtime.registry import WorkerPluginRegistry
from app.sync import build_sync_plan


def test_worker_plugin_registry_loads_jira_and_google_drive() -> None:
    registry = load_plugin_registry()

    plugin_ids = {plugin.plugin_id for plugin in registry.list_plugins()}

    assert plugin_ids == {"jira", "google_drive"}
    assert registry.get_by_connector_type("jira").build_sync_plan().supports_mcp_actions is True
    assert registry.get_by_connector_type("google_drive").build_sync_plan().supports_mcp_actions is False


def test_worker_plugin_registry_rejects_duplicate_plugin_ids() -> None:
    registry = WorkerPluginRegistry()
    plugin = load_plugin_registry().get_by_id("jira")

    registry.register(plugin)

    with pytest.raises(ValueError, match="Duplicate worker plugin id"):
        registry.register(plugin)


def test_build_sync_plan_uses_worker_plugin_registry() -> None:
    plan = build_sync_plan("jira")

    assert plan.connector_type == "jira"
    assert plan.steps[1] == "fetch project and issue deltas"
