from __future__ import annotations

from data_genie_plugin_base.api_runtime.types import (
    PluginActionDescriptor,
    PluginAuthDescriptor,
    PluginConfigField,
    PluginMetadata,
    PluginResourceDescriptor,
    PluginToolDefinitionSpec,
)
from data_genie_plugin_google_drive.i18n import load_i18n_catalog


SEARCH_SCHEMA = {
    "type": "object",
    "properties": {
        "query": {"type": "string", "description": "Search query."},
        "limit": {"type": "integer", "minimum": 10, "maximum": 25},
    },
    "additionalProperties": False,
}

READ_SCHEMA = {
    "type": "object",
    "properties": {
        "document_id": {
            "type": "string",
            "description": "The document_id UUID returned by a prior search tool call. Do NOT use the ID from source_url.",
        },
    },
    "additionalProperties": False,
}

GOOGLE_DRIVE_PLUGIN_METADATA = PluginMetadata(
    plugin_id="google_drive",
    connector_type="google_drive",
    label="Google Drive",
    supports_rag=True,
    supports_mcp_actions=False,
    status="first-wave",
    supported_auth_kinds=("service_account",),
    config_fields=(
        PluginConfigField(key="drive_id", input_name="driveId", required_group="drive_scope"),
        PluginConfigField(
            key="delegated_user_email",
            input_name="delegatedUserEmail",
            required=True,
        ),
        PluginConfigField(
            key="folder_ids",
            input_name="folderIds",
            input_type="string_list",
            required_group="drive_scope",
            show_in_edit=False,
        ),
    ),
    auth=PluginAuthDescriptor(kind="credential"),
    actions=(
        PluginActionDescriptor(
            key="add-folder",
            label="Add folder",
            description="Attach a Google Drive folder to this connector.",
        ),
        PluginActionDescriptor(
            key="sync-folder",
            label="Sync folder",
            description="Queue a sync for one configured Google Drive folder.",
        ),
        PluginActionDescriptor(
            key="remove-folder",
            label="Remove folder",
            description="Remove a configured Google Drive folder and queue cleanup sync.",
        ),
    ),
    resources=(
        PluginResourceDescriptor(
            key="folders",
            label="Folders",
            description="Configured Google Drive folders for this connector.",
        ),
    ),
    extra={
        "i18n": load_i18n_catalog(),
        "scope_label": "Folders",
        "scope_count_config_key": "folder_ids",
        "chat_guidance": [
            "Payroll, salary-slip, monthly reporting, and annual aggregation questions may require reading several separate files.",
            "Compare dates carefully and gather multiple months when answering yearly totals.",
            "For yearly totals or multi-month questions, open every relevant file autonomously before answering.",
        ],
    },
)

GOOGLE_DRIVE_TOOL_DEFINITIONS = (
    PluginToolDefinitionSpec(
        name="google_drive_search_documents",
        kind="search",
        description="Search authorized Google Drive documents in the company index.",
        parameters=SEARCH_SCHEMA,
    ),
    PluginToolDefinitionSpec(
        name="google_drive_read_document",
        kind="read",
        description="Open an authorized Google Drive document and return extracted content.",
        parameters=READ_SCHEMA,
    ),
)
