from __future__ import annotations

import app
import pytest

from data_genie_plugin_google_drive.shared.credentials import decode_service_account_secret


def test_google_drive_credential_helpers_are_available_to_worker() -> None:
    assert app is not None

    with pytest.raises(ValueError, match="bad json"):
        decode_service_account_secret(
            "{not-json}",
            invalid_json_message="bad json",
            invalid_type_message="bad type",
            exception_factory=ValueError,
        )
