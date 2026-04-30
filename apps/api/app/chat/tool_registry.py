from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.approvals.secrets import EnvironmentSecretResolver
from app.approvals.service import get_approval_service
from app.chat.tool_schemas import ChatTool

from app.db.session import SessionLocal
from data_genie_plugin_base import ConnectorType
from data_genie_plugin_base.api_runtime import get_plugin_registry
from data_genie_plugin_base.api_runtime.base import supports_chat_tools
from app.retrieval.service import RetrievalService


@dataclass(slots=True)
class ChatToolRegistry:
    retrieval_service: RetrievalService
    tools: tuple[Any, ...] = ()
    secret_resolver: EnvironmentSecretResolver = field(default_factory=EnvironmentSecretResolver)
    read_request_timeout_seconds: float = 30.0
    _plugin_registry: Any = field(init=False, repr=False)
    _tools_by_name: dict[str, Any] = field(init=False, repr=False)
    _search_tools_by_connector_type: dict[ConnectorType, ChatTool] = field(init=False, repr=False)
    _read_tools_by_connector_type: dict[ConnectorType, Any] = field(init=False, repr=False)
    _tool_definitions_by_name: dict[str, Any] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._plugin_registry = get_plugin_registry()
        self._tools_by_name: dict[str, Any] = {}
        self._search_tools_by_connector_type: dict[ConnectorType, ChatTool] = {}
        self._read_tools_by_connector_type: dict[ConnectorType, Any] = {}
        self._tool_definitions_by_name: dict[str, Any] = {}

        for plugin in self._plugin_registry.list_plugins():
            for tool_definition in plugin.get_tool_definitions():
                if tool_definition.name in self._tool_definitions_by_name:
                    raise ValueError(f"Duplicate tool definition name registered: {tool_definition.name}")
                self._tool_definitions_by_name[tool_definition.name] = tool_definition

        for tool in self.tools:
            if tool is None:
                continue
            self._register_tool(tool)

    def _register_tool(self, tool: Any) -> None:
        tool_name = getattr(tool, "name", None)
        if not isinstance(tool_name, str) or not tool_name:
            return
        if tool_name in self._tools_by_name:
            raise ValueError(f"Duplicate built chat tool registered: {tool_name}")
        self._tools_by_name[tool_name] = tool
        connector_type = getattr(tool, "connector_type", None)
        if connector_type is None:
            return
        tool_definition = self._tool_definitions_by_name.get(tool_name)
        if tool_definition is None:
            return
        if tool_definition.kind == "search":
            self._search_tools_by_connector_type[connector_type] = tool
        elif tool_definition.kind == "read":
            self._read_tools_by_connector_type[connector_type] = tool

    def get_search_tool(self, connector_type: ConnectorType) -> ChatTool:
        tool = self._search_tools_by_connector_type.get(connector_type)
        if tool is None:
            raise ValueError(f"Unsupported connector search tool: {connector_type}")
        return tool

    def get_read_tool(self, connector_type: ConnectorType):
        tool = self._read_tools_by_connector_type.get(connector_type)
        if tool is None:
            raise ValueError(f"Unsupported connector read tool: {connector_type}")
        return tool

    def get_tool_by_name(self, tool_name: str):
        tool = self._tools_by_name.get(tool_name)
        if tool is None:
            raise ValueError(f"Unsupported tool: {tool_name}")
        return tool

    def build_isolated_tool_by_name(self, tool_name: str) -> tuple[Any, Any | None]:
        tool = self._tools_by_name.get(tool_name)
        if tool is None:
            raise ValueError(f"Unsupported tool: {tool_name}")
        if self.retrieval_service is None:
            return tool, None
        connector_type = getattr(tool, "connector_type", None)
        if connector_type is None:
            return tool, None
        plugin = self._plugin_registry.get_by_connector_type(connector_type)
        return plugin.build_isolated_chat_tool(tool_name=tool_name, tool_registry=self)

    def get_tool_connector_type(self, tool_name: str) -> str | None:
        tool = self._tools_by_name.get(tool_name)
        connector_type = getattr(tool, "connector_type", None)
        return connector_type if isinstance(connector_type, str) else None

    def build_tool_definitions(
        self,
        *,
        connector_types,
    ) -> tuple[Any, ...]:
        definitions: list[Any] = []
        for connector_type in connector_types:
            try:
                plugin = self._plugin_registry.get_by_connector_type(connector_type)
            except KeyError:
                continue
            for tool_definition in plugin.get_tool_definitions():
                if tool_definition.kind == "write" and tool_definition.name not in self._tools_by_name:
                    continue
                definitions.append(
                    {
                        "name": tool_definition.name,
                        "kind": tool_definition.kind,
                        "description": tool_definition.description,
                        "parameters": tool_definition.parameters,
                    }
                )
        return tuple(definitions)

    def has_write_tool(self, connector_type: ConnectorType) -> bool:
        try:
            plugin = self._plugin_registry.get_by_connector_type(connector_type)
        except KeyError:
            return False
        return any(
            tool_definition.kind == "write" and tool_definition.name in self._tools_by_name
            for tool_definition in plugin.get_tool_definitions()
        )

    def get_tool_kind(self, tool_name: str) -> str | None:
        tool_definition = self._tool_definitions_by_name.get(tool_name)
        if tool_definition is None:
            return None
        return tool_definition.kind


def build_chat_tool_registry(session) -> ChatToolRegistry:
    retrieval_service = RetrievalService(session)
    secret_resolver = EnvironmentSecretResolver()
    approval_service = get_approval_service(session)
    plugins = get_plugin_registry().list_plugins()
    built_tools: dict[str, Any] = {}
    for plugin in plugins:
        if not supports_chat_tools(plugin):
            continue
        for tool in plugin.build_chat_tools(
            session=session,
            retrieval_service=retrieval_service,
            secret_resolver=secret_resolver,
            approval_service=approval_service,
            session_factory=SessionLocal,
        ):
            built_tools[getattr(tool, "name")] = tool

    return ChatToolRegistry(
        retrieval_service=retrieval_service,
        tools=tuple(built_tools.values()),
        secret_resolver=secret_resolver,
    )
