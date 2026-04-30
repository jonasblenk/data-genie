from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from data_genie_plugin_base import ConnectorType


PluginFieldInputType = Literal["text", "string_list"]
PluginToolKind = Literal["search", "read", "write"]
PluginRetrievalPrincipalFilterMode = Literal["metadata_principal_ids", "plugin_runtime"]


@dataclass(frozen=True, slots=True)
class PluginConfigField:
    key: str
    input_name: str
    label: str | None = None
    input_type: PluginFieldInputType = "text"
    placeholder: str | None = None
    help_text: str | None = None
    required: bool = False
    required_group: str | None = None
    show_in_create: bool = True
    show_in_edit: bool = True

    def to_dict(self) -> dict[str, object]:
        return {
            "key": self.key,
            "input_name": self.input_name,
            "label": self.label,
            "input_type": self.input_type,
            "placeholder": self.placeholder,
            "help_text": self.help_text,
            "required": self.required,
            "required_group": self.required_group,
            "show_in_create": self.show_in_create,
            "show_in_edit": self.show_in_edit,
        }


@dataclass(frozen=True, slots=True)
class PluginAuthDescriptor:
    kind: Literal["none", "credential", "oauth"] = "none"
    connect_label: str | None = None
    reconnect_label: str | None = None
    connect_after_create: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "connect_label": self.connect_label,
            "reconnect_label": self.reconnect_label,
            "connect_after_create": self.connect_after_create,
        }


@dataclass(frozen=True, slots=True)
class PluginActionDescriptor:
    key: str
    label: str
    description: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "key": self.key,
            "label": self.label,
            "description": self.description,
        }


@dataclass(frozen=True, slots=True)
class PluginResourceDescriptor:
    key: str
    label: str
    description: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "key": self.key,
            "label": self.label,
            "description": self.description,
        }


@dataclass(frozen=True, slots=True)
class PluginToolDefinitionSpec:
    name: str
    kind: PluginToolKind
    description: str
    parameters: dict[str, object]


@dataclass(frozen=True, slots=True)
class PluginMetadata:
    plugin_id: str
    connector_type: ConnectorType
    label: str
    supports_rag: bool
    supports_mcp_actions: bool
    status: str
    supported_auth_kinds: tuple[str, ...] = ()
    config_fields: tuple[PluginConfigField, ...] = ()
    auth: PluginAuthDescriptor = PluginAuthDescriptor()
    actions: tuple[PluginActionDescriptor, ...] = ()
    resources: tuple[PluginResourceDescriptor, ...] = ()
    retrieval_principal_filter_mode: PluginRetrievalPrincipalFilterMode = "metadata_principal_ids"
    extra: dict[str, object] = field(default_factory=dict)

    def to_catalog_entry(self) -> dict[str, object]:
        return {
            "plugin_id": self.plugin_id,
            "connector_type": self.connector_type,
            "label": self.label,
            "supports_rag": self.supports_rag,
            "supports_mcp_actions": self.supports_mcp_actions,
            "status": self.status,
            "supported_auth_kinds": list(self.supported_auth_kinds),
            "config_fields": [field.to_dict() for field in self.config_fields],
            "auth": self.auth.to_dict(),
            "actions": [action.to_dict() for action in self.actions],
            "resources": [resource.to_dict() for resource in self.resources],
            "retrieval_principal_filter_mode": self.retrieval_principal_filter_mode,
            "extra": dict(self.extra),
        }


@dataclass(frozen=True, slots=True)
class PluginRetrievalAuthorizationResult:
    candidate: object | None
    reason_code: str | None = None


def validate_tool_definitions(tool_definitions: Sequence[PluginToolDefinitionSpec]) -> None:
    seen_names: set[str] = set()
    for tool_definition in tool_definitions:
        if tool_definition.name in seen_names:
            raise ValueError(f"Duplicate plugin tool definition name: {tool_definition.name}")
        seen_names.add(tool_definition.name)


def validate_plugin_metadata(metadata: PluginMetadata) -> None:
    if not metadata.plugin_id.strip():
        raise ValueError("Plugin metadata must include a non-empty plugin_id.")
    if not metadata.label.strip():
        raise ValueError(f"Plugin {metadata.plugin_id!r} must include a non-empty label.")
    if metadata.auth.kind == "credential" and not metadata.supported_auth_kinds:
        raise ValueError(
            f"Plugin {metadata.plugin_id!r} uses credential auth but does not declare supported_auth_kinds."
        )
    _validate_unique_metadata_keys(
        plugin_id=metadata.plugin_id,
        values=[field.key for field in metadata.config_fields],
        item_label="config field key",
    )
    _validate_unique_metadata_keys(
        plugin_id=metadata.plugin_id,
        values=[action.key for action in metadata.actions],
        item_label="action key",
    )
    _validate_unique_metadata_keys(
        plugin_id=metadata.plugin_id,
        values=[resource.key for resource in metadata.resources],
        item_label="resource key",
    )


def _validate_unique_metadata_keys(*, plugin_id: str, values: Sequence[str], item_label: str) -> None:
    seen_values: set[str] = set()
    for raw_value in values:
        value = raw_value.strip()
        if not value:
            raise ValueError(f"Plugin {plugin_id!r} has an empty {item_label}.")
        if value in seen_values:
            raise ValueError(f"Plugin {plugin_id!r} has a duplicate {item_label}: {value}")
        seen_values.add(value)
