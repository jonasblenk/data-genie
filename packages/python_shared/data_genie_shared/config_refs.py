from __future__ import annotations

from collections.abc import Mapping
import json
import os

ENV_REFERENCE_PREFIX = "env:"


class ConfigReferenceError(ValueError):
    pass


def parse_env_reference(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip()
    if len(normalized) < len(ENV_REFERENCE_PREFIX):
        return None
    if normalized[: len(ENV_REFERENCE_PREFIX)].lower() != ENV_REFERENCE_PREFIX:
        return None
    env_var_name = normalized[len(ENV_REFERENCE_PREFIX) :].strip()
    return env_var_name or None


def resolve_raw_value(
    value: object,
    *,
    environ: Mapping[str, str] | None = None,
) -> object:
    env_var_name = parse_env_reference(value)
    if env_var_name is None:
        return value
    resolved_environ = os.environ if environ is None else environ
    resolved_value = resolved_environ.get(env_var_name)
    if resolved_value is None:
        raise ConfigReferenceError(f"Environment variable {env_var_name!r} is not set.")
    return resolved_value


def resolve_string_value(
    value: object,
    *,
    environ: Mapping[str, str] | None = None,
    allow_none: bool = True,
) -> str | None:
    resolved_value = resolve_raw_value(value, environ=environ)
    if resolved_value is None:
        if allow_none:
            return None
        raise ConfigReferenceError("Expected a string value.")
    if not isinstance(resolved_value, str):
        raise ConfigReferenceError("Expected a string value.")
    normalized = resolved_value.strip()
    if normalized:
        return normalized
    if allow_none:
        return None
    raise ConfigReferenceError("Expected a non-empty string value.")


def resolve_float_value(
    value: object,
    *,
    environ: Mapping[str, str] | None = None,
    allow_none: bool = True,
) -> float | None:
    resolved_value = resolve_raw_value(value, environ=environ)
    if resolved_value is None:
        if allow_none:
            return None
        raise ConfigReferenceError("Expected a numeric value.")
    if isinstance(resolved_value, bool):
        raise ConfigReferenceError("Expected a numeric value.")
    if isinstance(resolved_value, int | float):
        return float(resolved_value)
    if not isinstance(resolved_value, str):
        raise ConfigReferenceError("Expected a numeric value.")
    normalized = resolved_value.strip()
    if not normalized:
        if allow_none:
            return None
        raise ConfigReferenceError("Expected a numeric value.")
    try:
        return float(normalized)
    except ValueError as exc:
        raise ConfigReferenceError("Expected a numeric value.") from exc


def resolve_string_list_value(
    value: object,
    *,
    environ: Mapping[str, str] | None = None,
) -> list[str]:
    resolved_value = resolve_raw_value(value, environ=environ)
    if resolved_value is None:
        return []
    if isinstance(resolved_value, list):
        values = resolved_value
    elif isinstance(resolved_value, str):
        normalized = resolved_value.strip()
        if not normalized:
            return []
        if normalized.startswith("["):
            try:
                parsed = json.loads(normalized)
            except json.JSONDecodeError as exc:
                raise ConfigReferenceError("Expected a string list value.") from exc
            if not isinstance(parsed, list):
                raise ConfigReferenceError("Expected a string list value.")
            values = parsed
        else:
            values = [part.strip() for part in normalized.split(",")]
    else:
        raise ConfigReferenceError("Expected a string list value.")
    normalized_values: list[str] = []
    for entry in values:
        if not isinstance(entry, str):
            raise ConfigReferenceError("Expected a string list value.")
        normalized = entry.strip()
        if normalized:
            normalized_values.append(normalized)
    return normalized_values