from __future__ import annotations

from dataclasses import dataclass, field

from data_genie_plugin_base import ConnectorType
from data_genie_plugin_base.api_runtime.base import ApplicationPlugin
from data_genie_plugin_base.api_runtime.types import PluginMetadata, validate_plugin_metadata, validate_tool_definitions


@dataclass(slots=True)
class PluginRegistry:
    _plugins_by_id: dict[str, ApplicationPlugin] = field(default_factory=dict)
    _plugins_by_type: dict[ConnectorType, ApplicationPlugin] = field(default_factory=dict)
    _tool_definitions_by_name: dict[str, str] = field(default_factory=dict)

    def register(self, plugin: ApplicationPlugin) -> None:
        validate_plugin_metadata(plugin.metadata)
        if plugin.plugin_id in self._plugins_by_id:
            raise ValueError(f"Duplicate plugin id: {plugin.plugin_id}")
        if plugin.connector_type in self._plugins_by_type:
            raise ValueError(f"Duplicate plugin connector type: {plugin.connector_type}")
        tool_definitions = tuple(plugin.get_tool_definitions())
        validate_tool_definitions(tool_definitions)
        for tool_definition in tool_definitions:
            registered_plugin_id = self._tool_definitions_by_name.get(tool_definition.name)
            if registered_plugin_id is not None:
                raise ValueError(
                    f"Duplicate plugin tool definition name across plugins: {tool_definition.name} "
                    f"({registered_plugin_id} and {plugin.plugin_id})"
                )
        self._plugins_by_id[plugin.plugin_id] = plugin
        self._plugins_by_type[plugin.connector_type] = plugin
        for tool_definition in tool_definitions:
            self._tool_definitions_by_name[tool_definition.name] = plugin.plugin_id

    def list_plugins(self) -> tuple[ApplicationPlugin, ...]:
        return tuple(self._plugins_by_id.values())

    def list_metadata(self) -> tuple[PluginMetadata, ...]:
        return tuple(plugin.metadata for plugin in self.list_plugins())

    def get_by_id(self, plugin_id: str) -> ApplicationPlugin:
        plugin = self._plugins_by_id.get(plugin_id)
        if plugin is None:
            raise KeyError(f"Unknown plugin id: {plugin_id}")
        return plugin

    def get_by_connector_type(self, connector_type: ConnectorType) -> ApplicationPlugin:
        plugin = self._plugins_by_type.get(connector_type)
        if plugin is None:
            raise KeyError(f"Unknown connector plugin for type: {connector_type}")
        return plugin
