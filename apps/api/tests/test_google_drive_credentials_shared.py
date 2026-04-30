from __future__ import annotations

import app

from data_genie_plugin_google_drive.shared.credentials import (
    decode_service_account_secret,
    require_service_account_field,
)


def test_google_drive_credential_helpers_are_available_to_api() -> None:
    assert app is not None

    payload = decode_service_account_secret(
        '{"client_email":"robot@example.com"}',
        invalid_json_message="bad json",
        invalid_type_message="bad type",
        exception_factory=ValueError,
    )

    assert payload["client_email"] == "robot@example.com"
    assert (
        require_service_account_field(
            payload,
            "client_email",
            normalize_string=lambda value: value if isinstance(value, str) else None,
            missing_field_message="missing {key}",
            exception_factory=ValueError,
        )
        == "robot@example.com"
    )
