from data_genie_plugin_google_drive.api.metadata import GOOGLE_DRIVE_PLUGIN_METADATA


def test_metadata_has_expected_fields() -> None:
    assert GOOGLE_DRIVE_PLUGIN_METADATA.plugin_id == "google_drive"
    assert GOOGLE_DRIVE_PLUGIN_METADATA.connector_type == "google_drive"
    assert GOOGLE_DRIVE_PLUGIN_METADATA.supports_rag is True
    assert any(
        field.key == "delegated_user_email"
        for field in GOOGLE_DRIVE_PLUGIN_METADATA.config_fields
    )
