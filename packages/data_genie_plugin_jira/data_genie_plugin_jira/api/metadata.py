from __future__ import annotations

from data_genie_plugin_base.api_runtime.types import PluginAuthDescriptor, PluginConfigField, PluginMetadata, PluginToolDefinitionSpec
from data_genie_plugin_jira.i18n import load_i18n_catalog

SEARCH_SCHEMA = {
    "type": "object",
    "properties": {"query": {"type": "string", "description": "Search query."}, "limit": {"type": "integer", "minimum": 10, "maximum": 25}},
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

WRITE_SCHEMA = {
    "type": "object",
    "properties": {
        "issue_key": {"type": "string"},
        "operations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "enum": ["comment", "transition", "assign", "edit_fields"]},
                    "comment_body": {"type": "string"},
                    "transition_name": {"type": "string"},
                    "account_id": {"type": ["string", "null"]},
                    "fields": {"type": "object"},
                },
                "required": ["type"],
                "additionalProperties": False,
            },
            "minItems": 1,
        },
    },
    "required": ["issue_key", "operations"],
    "additionalProperties": False,
}

JIRA_PLUGIN_METADATA = PluginMetadata(
    plugin_id="jira",
    connector_type="jira",
    label="Jira",
    supports_rag=True,
    supports_mcp_actions=True,
    status="first-wave",
    supported_auth_kinds=("oauth", "oauth_refresh_token"),
    retrieval_principal_filter_mode="plugin_runtime",
    config_fields=(
        PluginConfigField(key="base_url", input_name="baseUrl", required=True),
        PluginConfigField(
            key="project_keys",
            input_name="projectKeys",
            input_type="string_list",
            required=True,
        ),
    ),
    auth=PluginAuthDescriptor(
        kind="oauth",
        connect_label="Connect Jira",
        reconnect_label="Reconnect Jira",
        connect_after_create=True,
    ),
    extra={
        "i18n": load_i18n_catalog(),
        "scope_label": "Projects",
        "scope_count_config_key": "project_keys",
        "chat_guidance": [
            "Search with concise keyword or issue-key queries for broad recall; use JQL-style terms like project key, status, or assignee for precision.",
            "Use jira_read_issue when you have a document_id or issue key and need full detail; use jira_search_issues to discover relevant issues first.",
            '\"next tasks\" usually map to open issues, subtasks, assignee ownership, or issue status.',
        ],
        "write_action_guidance": [
            "Only propose a Jira write action when the issue key and requested change are both clear from the conversation.",
            "If the user is ambiguous about the exact Jira change, do not call the write tool yet.",
            "If the user explicitly asks to comment on, transition, assign, or edit a specific Jira issue, call jira_update_issue instead of merely suggesting the change in prose.",
            "Do not answer with 'I can suggest' or 'If you want, I can' when the requested Jira update is already clear enough to draft as a pending approval.",
        ],
    },
)

JIRA_TOOL_DEFINITIONS = (
    PluginToolDefinitionSpec(name="jira_search_issues", kind="search", description="Search authorized Jira issues in the company index.", parameters=SEARCH_SCHEMA),
    PluginToolDefinitionSpec(name="jira_read_issue", kind="read", description="Open an authorized Jira issue and return the latest issue details.", parameters=READ_SCHEMA),
    PluginToolDefinitionSpec(name="jira_update_issue", kind="write", description="Create a pending approval request for one or more Jira issue updates.", parameters=WRITE_SCHEMA),
)
