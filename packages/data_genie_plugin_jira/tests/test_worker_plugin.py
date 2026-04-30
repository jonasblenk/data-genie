from data_genie_plugin_base import ConnectorSyncPlan
from data_genie_plugin_jira.worker.plugin import JiraWorkerPlugin


plugin = JiraWorkerPlugin()


def test_plugin_identity() -> None:
    assert plugin.connector_type == "jira"
    assert plugin.plugin_id == "jira"


def test_build_sync_plan() -> None:
    plan = plugin.build_sync_plan()
    assert isinstance(plan, ConnectorSyncPlan)
    assert plan.connector_type == "jira"
    assert len(plan.steps) > 0


def test_format_chunk_content_returns_body() -> None:
    result = plugin.format_chunk_content(
        title="Issue", path_text=None, body="description"
    )
    assert result == "description"
