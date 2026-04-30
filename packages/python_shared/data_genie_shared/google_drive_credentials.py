from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, TypeVar

TException = TypeVar("TException", bound=BaseException)


def decode_service_account_secret(
    secret_value: str,
    *,
    invalid_json_message: str,
    invalid_type_message: str,
    exception_factory: Callable[[str], TException],
) -> dict[str, Any]:
    try:
        payload = json.loads(secret_value)
    except json.JSONDecodeError as exc:
        raise exception_factory(invalid_json_message) from exc

    if not isinstance(payload, dict):
        raise exception_factory(invalid_type_message)

    return payload


def require_service_account_field(
    payload: dict[str, Any],
    key: str,
    *,
    normalize_string: Callable[[object], str | None],
    missing_field_message: str,
    exception_factory: Callable[[str], TException],
) -> str:
    value = normalize_string(payload.get(key))
    if value is None:
        raise exception_factory(missing_field_message.format(key=key))
    return value
