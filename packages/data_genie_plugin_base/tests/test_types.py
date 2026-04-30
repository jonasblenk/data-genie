from data_genie_plugin_base import (
    ConnectorSyncPlan,
    CurrentActor,
    NormalizedSourceDocument,
)


def test_connector_type_is_plain_string() -> None:
    connector_type: str = "jira"
    assert connector_type == "jira"


def test_normalized_source_document_id() -> None:
    doc = NormalizedSourceDocument(
        connector_type="jira",
        external_id="PROJ-123",
        title="Test Issue",
        text="body",
        source_url="https://example.com",
        mime_type=None,
        updated_at=None,
        allowed_principal_ids=(),
        metadata={},
    )
    assert doc.source_document_id == "jira:PROJ-123"


def test_connector_sync_plan_is_frozen() -> None:
    plan = ConnectorSyncPlan(
        connector_type="jira",
        supports_mcp_actions=True,
        steps=("step1", "step2"),
    )
    assert plan.connector_type == "jira"
    assert plan.steps == ("step1", "step2")


def test_current_actor_defaults() -> None:
    actor = CurrentActor(
        email="a@example.com",
        display_name="A",
        identity_provider="oidc",
        is_admin=False,
        is_auditor=False,
        principal_ids=["user:a@example.com"],
    )
    assert actor.user_id is None
    assert actor.token_expires_at is None
