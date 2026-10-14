from __future__ import annotations

from datetime import UTC, datetime
import json

from app.admin_settings.http_transport import HttpTransport
from app.admin_settings.provider_catalog import provider_catalog_entry, provider_label
from data_genie_shared.parsing import read_string as _read_string


class ProviderModelDiscoveryError(RuntimeError):
    pass


def discover_provider_models(
    *,
    provider_id: str,
    base_url: str,
    api_key: str,
    transport: HttpTransport,
) -> list[dict[str, object]]:
    normalized_provider_id = provider_id.strip().lower()
    if normalized_provider_id == "anthropic":
        return _discover_anthropic_models(base_url=base_url, api_key=api_key, transport=transport)
    return _discover_openai_compatible_models(
        provider_id=normalized_provider_id,
        base_url=base_url,
        api_key=api_key,
        transport=transport,
    )


def _discover_openai_compatible_models(
    *,
    provider_id: str,
    base_url: str,
    api_key: str,
    transport: HttpTransport,
) -> list[dict[str, object]]:
    status_code, body = transport.request(
        method="GET",
        url=f"{base_url.rstrip('/')}/models",
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        body=None,
    )
    payload = _decode_json_response(provider_id=provider_id, status_code=status_code, body=body)
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, list):
        raise ProviderModelDiscoveryError(
            f"{provider_label(provider_id)} did not return a model list."
        )

    discovered: list[dict[str, object]] = []
    for entry in data:
        if not isinstance(entry, dict):
            continue
        model_id = _read_string(entry.get("id"))
        if model_id is None or not _looks_like_chat_model(model_id):
            continue
        discovered.append(
            _build_discovered_model_record(
                provider_id=provider_id,
                model_id=model_id,
                display_label=_read_string(entry.get("name"))
                or _read_string(entry.get("display_name")),
                released_at=_extract_release_date(entry),
            )
        )
    return _dedupe_discovered_model_records(discovered)


def _discover_anthropic_models(
    *,
    base_url: str,
    api_key: str,
    transport: HttpTransport,
) -> list[dict[str, object]]:
    status_code, body = transport.request(
        method="GET",
        url=f"{base_url.rstrip('/')}/models",
        headers={
            "Accept": "application/json",
            "anthropic-version": "2023-06-01",
            "x-api-key": api_key,
        },
        body=None,
    )
    payload = _decode_json_response(provider_id="anthropic", status_code=status_code, body=body)
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, list):
        raise ProviderModelDiscoveryError("Anthropic did not return a model list.")

    discovered: list[dict[str, object]] = []
    for entry in data:
        if not isinstance(entry, dict):
            continue
        model_id = _read_string(entry.get("id"))
        if model_id is None or not _looks_like_chat_model(model_id):
            continue
        discovered.append(
            _build_discovered_model_record(
                provider_id="anthropic",
                model_id=model_id,
                display_label=_read_string(entry.get("display_name"))
                or _read_string(entry.get("name")),
                released_at=_extract_release_date(entry),
            )
        )
    return _dedupe_discovered_model_records(discovered)


def _decode_json_response(*, provider_id: str, status_code: int, body: bytes) -> dict[str, object]:
    try:
        payload = json.loads(body.decode("utf-8")) if body else {}
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProviderModelDiscoveryError(
            f"{provider_label(provider_id)} returned an invalid model-discovery response."
        ) from exc

    if not 200 <= status_code < 300:
        detail = _extract_provider_error_detail(payload)
        message = (
            detail
            or f"{provider_label(provider_id)} model discovery failed with status {status_code}."
        )
        raise ProviderModelDiscoveryError(message)

    return payload if isinstance(payload, dict) else {}


def _extract_provider_error_detail(payload: object) -> str | None:
    if isinstance(payload, dict):
        direct_detail = _read_string(payload.get("detail"))
        if direct_detail is not None:
            return direct_detail
        direct_error = _read_string(payload.get("error"))
        if direct_error is not None:
            return direct_error
        nested_error = payload.get("error")
        if isinstance(nested_error, dict):
            for key in ("message", "detail", "type"):
                value = _read_string(nested_error.get(key))
                if value is not None:
                    return value
    return None


def _looks_like_chat_model(model_id: str) -> bool:
    normalized = model_id.strip().lower()
    blocked_tokens = (
        "embed",
        "embedding",
        "dall-e",
        "moderation",
        "whisper",
        "tts",
        "transcribe",
        "speech",
        "image",
        "rerank",
    )
    return not any(token in normalized for token in blocked_tokens)


def _build_discovered_model_record(
    *,
    provider_id: str,
    model_id: str,
    display_label: str | None,
    released_at: str | None,
) -> dict[str, object]:
    catalog_entry = provider_catalog_entry(provider_id)
    suggestions = (
        catalog_entry.get("llmModelSuggestions") if isinstance(catalog_entry, dict) else None
    )
    catalog_label = None
    if isinstance(suggestions, list):
        for suggestion in suggestions:
            if not isinstance(suggestion, dict):
                continue
            if _read_string(suggestion.get("modelId")) == model_id:
                catalog_label = _read_string(suggestion.get("label"))
                break

    return {
        "key": f"{provider_id}:{model_id}",
        "model_id": model_id,
        "label": catalog_label or display_label or model_id,
        "released_at": released_at,
        "origin": "catalog" if catalog_label is not None else "custom",
    }


def _dedupe_discovered_model_records(models: list[dict[str, object]]) -> list[dict[str, object]]:
    deduped: dict[str, dict[str, object]] = {}
    for model in models:
        model_id = _read_string(model.get("model_id"))
        if model_id is None:
            continue
        deduped[model_id] = model
    return sorted(
        deduped.values(),
        key=lambda model: (
            0 if _read_string(model.get("released_at")) is not None else 1,
            _read_string(model.get("released_at")) or "",
            str(model["model_id"]),
        ),
        reverse=True,
    )


def _extract_release_date(entry: dict[str, object]) -> str | None:
    created_at = _read_string(entry.get("created_at")) or _read_string(entry.get("released_at"))
    if created_at is not None:
        try:
            normalized = created_at.replace("Z", "+00:00")
            parsed = datetime.fromisoformat(normalized)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=UTC)
            return parsed.astimezone(UTC).isoformat()
        except ValueError:
            return None

    created_timestamp = entry.get("created")
    if isinstance(created_timestamp, (int, float)):
        try:
            return datetime.fromtimestamp(created_timestamp, tz=UTC).isoformat()
        except (OverflowError, OSError, ValueError):
            return None

    return None
