from data_genie_plugin_jira.api.metadata import JIRA_PLUGIN_METADATA


def test_metadata_has_expected_fields() -> None:
    assert JIRA_PLUGIN_METADATA.plugin_id == "jira"
    assert JIRA_PLUGIN_METADATA.connector_type == "jira"
    assert JIRA_PLUGIN_METADATA.supports_rag is True
    assert any(field.key == "base_url" for field in JIRA_PLUGIN_METADATA.config_fields)
