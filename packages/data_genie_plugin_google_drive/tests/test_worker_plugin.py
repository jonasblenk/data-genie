from data_genie_plugin_base import ConnectorSyncPlan
from data_genie_plugin_google_drive.worker.plugin import GoogleDriveWorkerPlugin


plugin = GoogleDriveWorkerPlugin()


def test_plugin_identity() -> None:
    assert plugin.connector_type == "google_drive"
    assert plugin.plugin_id == "google_drive"


def test_build_sync_plan() -> None:
    plan = plugin.build_sync_plan()
    assert isinstance(plan, ConnectorSyncPlan)
    assert plan.connector_type == "google_drive"
    assert len(plan.steps) > 0


def test_format_chunk_content_includes_title_and_path() -> None:
    result = plugin.format_chunk_content(
        title="Doc", path_text="Folder / Doc", body="content"
    )
    assert "Document: Doc" in result
    assert "Path: Folder / Doc" in result
    assert "content" in result
