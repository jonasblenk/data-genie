from __future__ import annotations

from app.chat.providers import ProviderToolDefinition
from app.chat.system_prompt import build_grounded_system_prompt, build_write_action_system_prompt
from data_genie_plugin_base import ConnectorType


def test_grounded_system_prompt_only_mentions_write_plugins_in_scope() -> None:
    prompt = build_grounded_system_prompt(connector_types=("google_drive",))

    assert "Connector write actions are never auto-executed in this chat flow." in prompt
    assert "Jira write actions should use these approval-request tools" not in prompt


def test_grounded_system_prompt_includes_plugin_write_guidance_for_jira() -> None:
    prompt = build_grounded_system_prompt(connector_types=("jira",))

    assert "Jira write actions should use these approval-request tools" in prompt
    assert "jira_update_issue" in prompt
    assert "Only propose a Jira write action when the issue key and requested change are both clear" in prompt
    assert "call the approval-request tool instead of only describing or suggesting the change" in prompt
    assert "Do not answer with 'I can suggest' or 'If you want, I can'" in prompt


def test_write_action_system_prompt_uses_tool_descriptions_and_extra_guidance() -> None:
    prompt = build_write_action_system_prompt(
        connector_label="Jira",
        tools=(
            ProviderToolDefinition(
                name="jira_update_issue",
                description="Create a pending approval request for one or more Jira issue updates.",
                parameters={},
            ),
        ),
        extra_guidance=("Only propose an update when the issue key is explicit.",),
    )

    assert "- jira_update_issue: Create a pending approval request for one or more Jira issue updates." in prompt
    assert "- Only propose an update when the issue key is explicit." in prompt
