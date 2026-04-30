from __future__ import annotations

from collections.abc import Sequence


SUPPORTED_SEARCH_LANGUAGE_IDS = ("en", "de", "fr", "es", "it", "nl", "hu")
DEFAULT_AVAILABLE_SEARCH_LANGUAGE_IDS = ("en", "de")
DEFAULT_SELECTED_SEARCH_LANGUAGE_IDS = ("en", "de")


def normalize_search_language_ids(values: Sequence[str] | None) -> tuple[str, ...]:
    seen: set[str] = set()
    normalized: list[str] = []
    for value in values or ():
        candidate = value.strip().lower()
        if not candidate or candidate in seen:
            continue
        if candidate not in SUPPORTED_SEARCH_LANGUAGE_IDS:
            continue
        seen.add(candidate)
        normalized.append(candidate)
    return tuple(normalized)


def resolve_search_language_settings(
    *,
    available_search_languages: Sequence[str] | None,
    default_search_languages: Sequence[str] | None,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    available = normalize_search_language_ids(available_search_languages)
    defaults = normalize_search_language_ids(default_search_languages)

    if not available:
        available = DEFAULT_AVAILABLE_SEARCH_LANGUAGE_IDS

    resolved_defaults = tuple(language for language in defaults if language in available)
    if not resolved_defaults:
        resolved_defaults = tuple(
            language for language in DEFAULT_SELECTED_SEARCH_LANGUAGE_IDS if language in available
        )
    if not resolved_defaults:
        resolved_defaults = available[:1]

    return available, resolved_defaults



