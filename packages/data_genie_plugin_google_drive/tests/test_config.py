import pytest
from fastapi import HTTPException

from data_genie_plugin_google_drive.api.config import (
    validate_google_drive_connector_config,
    read_google_drive_folder_ids,
)


def test_validate_google_drive_config_accepts_valid_config() -> None:
    validate_google_drive_connector_config(
        {"delegated_user_email": "admin@example.com", "folder_ids": ["folder1"]}
    )


def test_validate_google_drive_config_rejects_missing_delegated_email() -> None:
    with pytest.raises(HTTPException) as exc_info:
        validate_google_drive_connector_config({"folder_ids": ["folder1"]})
    assert exc_info.value.status_code == 400


def test_read_google_drive_folder_ids() -> None:
    assert read_google_drive_folder_ids({"folder_ids": ["a", "b"]}) == ["a", "b"]
    assert read_google_drive_folder_ids(None) == []
    assert read_google_drive_folder_ids({}) == []
