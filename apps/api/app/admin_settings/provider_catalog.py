from __future__ import annotations

from functools import cache
import json
from pathlib import Path

from data_genie_shared.parsing import read_string as _read_string


def provider_catalog_path() -> Path:
    return Path(__file__).resolve().parents[4] / "packages" / "shared" / "provider-catalog.json"


@cache
def provider_catalog() -> list[dict[str, object]]:
    with provider_catalog_path().open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    return data if isinstance(data, list) else []


def provider_catalog_entry(provider_id: str) -> dict[str, object]:
    normalized = provider_id.strip().lower()
    return next(
        (
            entry
            for entry in provider_catalog()
            if isinstance(entry, dict) and _read_string(entry.get("id")) == normalized
        ),
        {},
    )


def provider_label(provider_id: str) -> str:
    return provider_catalog_entry(provider_id).get("label", provider_id.replace("_", " ").title())  # type: ignore[return-value]


def managed_provider_ids() -> tuple[str, ...]:
    return tuple(
        provider_id
        for entry in provider_catalog()
        if isinstance(entry, dict)
        for provider_id in [_read_string(entry.get("id"))]
        if provider_id is not None
    )


def embedding_provider_ids() -> tuple[str, ...]:
    provider_ids = [
        provider_id
        for provider_id in managed_provider_ids()
        if provider_id != "anthropic"
    ]
    return (*provider_ids, "disabled")


def is_runtime_supported_provider(provider_id: str) -> bool:
    return bool(provider_catalog_entry(provider_id).get("runtimeSupported"))


def is_embedding_runtime_supported_provider(provider_id: str) -> bool:
    return bool(provider_catalog_entry(provider_id).get("embeddingsSupported"))
