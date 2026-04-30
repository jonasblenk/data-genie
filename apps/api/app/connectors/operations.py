from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.connectors.schemas import OperationsSummary


def build_operations_summary(
    *,
    connectors: Sequence[Any],
    worker_drains: Sequence[Any],
) -> OperationsSummary:
    connector_items = [_model_dump_python(connector) for connector in connectors]
    worker_drain_items = [_model_dump_python(event) for event in worker_drains]
    attention_connectors = [
        {
            "connector_id": connector["id"],
            "name": connector["name"],
            "plugin_id": connector["plugin_id"],
            "connector_type": connector["connector_type"],
            "status": connector["status"],
            "attention_reasons": connector["health"]["attention_reasons"],
            "backlog_age_band": connector["health"]["backlog_age_band"],
            "oldest_backlog_age_minutes": connector["health"]["oldest_backlog_age_minutes"],
            "consecutive_failure_count": connector["health"]["consecutive_failure_count"],
            "latest_sync_job_status": None
            if connector["latest_sync_job"] is None
            else connector["latest_sync_job"]["status"],
            "latest_removed_document_count": connector["health"]["latest_removed_document_count"],
            "latest_fail_closed_removed_document_count": connector["health"].get(
                "latest_fail_closed_removed_document_count",
                0,
            ),
            "latest_ambiguous_scope_count": connector["health"]["latest_ambiguous_scope_count"],
            "latest_ambiguous_acl_count": connector["health"]["latest_ambiguous_acl_count"],
            "latest_acl_hidden_count": connector["health"]["latest_acl_hidden_count"],
            "plugin_health": _read_plugin_health_summary(connector["health"]),
        }
        for connector in connector_items
        if connector["health"]["attention_reasons"]
    ]
    warning_drains = [
        event for event in worker_drain_items if event["severity"] == "warning" and event["event_name"] != "worker.drain.failed"
    ]
    failed_drains = [event for event in worker_drain_items if event["event_name"] == "worker.drain.failed"]
    most_recent_drain_at = None if not worker_drain_items else worker_drain_items[0]["created_at"]

    return OperationsSummary.model_validate({
        "total_connectors": len(connector_items),
        "healthy_connectors": sum(1 for connector in connector_items if connector["health"]["is_healthy"]),
        "unhealthy_connectors": sum(1 for connector in connector_items if not connector["health"]["is_healthy"]),
        "connectors_with_backlog": sum(
            1 for connector in connector_items if connector["health"]["backlog_job_count"] > 0
        ),
        "connectors_with_running_jobs": sum(
            1 for connector in connector_items if connector["health"]["running_job_count"] > 0
        ),
        "connectors_with_consecutive_failures": sum(
            1 for connector in connector_items if connector["health"]["consecutive_failure_count"] > 0
        ),
        "stalled_connectors": sum(
            1 for connector in connector_items if connector["health"]["backlog_age_band"] == "stalled"
        ),
        "connectors_with_acl_gaps": sum(
            1
            for connector in connector_items
            if _has_acl_attention_reasons(connector["health"]["attention_reasons"])
        ),
        "connectors_with_scope_gaps": sum(
            1 for connector in connector_items if connector["health"]["latest_ambiguous_scope_count"] > 0
        ),
        "connectors_with_fail_closed_removals": sum(
            1
            for connector in connector_items
            if connector["health"].get("latest_fail_closed_removed_document_count", 0) > 0
        ),
        "recent_warning_drains": len(warning_drains),
        "recent_failed_drains": len(failed_drains),
        "most_recent_drain_at": most_recent_drain_at,
        "attention_connectors": attention_connectors[:8],
    })


def _read_plugin_health_summary(health: Mapping[str, object]) -> dict[str, object]:
    plugin_health = health.get("plugin_health")
    return dict(plugin_health) if isinstance(plugin_health, dict) else {}


def _has_acl_attention_reasons(attention_reasons: Sequence[object]) -> bool:
    return any(
        isinstance(reason, str)
        and (
            reason == "acl_gaps_detected"
            or reason == "fail_closed_acl_removals"
            or reason.endswith("_acl_incomplete")
        )
        for reason in attention_reasons
    )


def _model_dump_python(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="python")
    if isinstance(value, Mapping):
        return dict(value)
    return value
