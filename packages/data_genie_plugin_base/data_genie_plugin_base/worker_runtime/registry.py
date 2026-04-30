from __future__ import annotations

from dataclasses import dataclass, field

from data_genie_plugin_base import ConnectorType
from data_genie_plugin_base.worker_runtime.base import WorkerPlugin


@dataclass(slots=True)
class WorkerPluginRegistry:
    _plugins_by_id: dict[str, WorkerPlugin] = field(default_factory=dict)
    _plugins_by_connector_type: dict[ConnectorType, WorkerPlugin] = field(default_factory=dict)

    def register(self, plugin: WorkerPlugin) -> None:
        if plugin.plugin_id in self._plugins_by_id:
            raise ValueError(f"Duplicate worker plugin id: {plugin.plugin_id}")
        if plugin.connector_type in self._plugins_by_connector_type:
            raise ValueError(f"Duplicate worker plugin connector type: {plugin.connector_type}")
        self._plugins_by_id[plugin.plugin_id] = plugin
        self._plugins_by_connector_type[plugin.connector_type] = plugin

    def list_plugins(self) -> tuple[WorkerPlugin, ...]:
        return tuple(self._plugins_by_id.values())

    def get_by_id(self, plugin_id: str) -> WorkerPlugin:
        plugin = self._plugins_by_id.get(plugin_id)
        if plugin is None:
            raise KeyError(f"Unknown worker plugin id: {plugin_id}")
        return plugin

    def get_by_connector_type(self, connector_type: ConnectorType) -> WorkerPlugin:
        plugin = self._plugins_by_connector_type.get(connector_type)
        if plugin is None:
            raise KeyError(f"Unknown worker plugin connector type: {connector_type}")
        return plugin
