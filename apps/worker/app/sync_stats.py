from __future__ import annotations

from dataclasses import dataclass

from data_genie_plugin_base import ConnectorType


@dataclass(frozen=True, slots=True)
class SyncRunSummary:
    job_id: str
    connector_id: str
    connector_type: ConnectorType
    status: str
    document_count: int
    chunk_count: int
    fetch_seconds: float = 0.0
    normalize_seconds: float = 0.0
    embed_seconds: float = 0.0
    db_write_seconds: float = 0.0
    cleanup_seconds: float = 0.0
    bottleneck_stage: str | None = None
    bottleneck_seconds: float = 0.0


def round_timing(value: float) -> float:
    return round(max(value, 0.0), 3)


def round_timing_map(values: dict[str, float]) -> dict[str, float]:
    return {key: round_timing(value) for key, value in values.items()}


def select_bottleneck(values: dict[str, float]) -> tuple[str | None, float]:
    if not values:
        return None, 0.0
    stage, seconds = max(values.items(), key=lambda item: item[1])
    return stage, max(seconds, 0.0)
