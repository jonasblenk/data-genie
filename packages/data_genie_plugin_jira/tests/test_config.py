import pytest
from fastapi import HTTPException

from data_genie_plugin_jira.api.config import validate_jira_connector_config


def test_validate_jira_config_accepts_valid_config() -> None:
    validate_jira_connector_config(
        {"base_url": "https://jira.example.com", "project_keys": ["PROJ"]}
    )


def test_validate_jira_config_rejects_invalid_base_url_reference() -> None:
    with pytest.raises(HTTPException) as exc_info:
        validate_jira_connector_config({"base_url": {"invalid": "ref"}, "project_keys": ["PROJ"]})
    assert exc_info.value.status_code == 400


def test_validate_jira_config_rejects_empty_project_keys() -> None:
    with pytest.raises(HTTPException) as exc_info:
        validate_jira_connector_config(
            {"base_url": "https://jira.example.com", "project_keys": []}
        )
    assert exc_info.value.status_code == 400
