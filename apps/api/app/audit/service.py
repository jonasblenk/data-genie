from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import Request


def build_request_audit_event(
    *,
    request: Request,
    status_code: int,
    actor_id: str | None,
    severity: str = "info",
) -> dict[str, Any]:
    return {
        "event_name": "http.request.completed",
        "severity": severity,
        "request_id": request.state.request_id,
        "actor_id": actor_id,
        "target_type": "http.route",
        "target_id": request.url.path,
        "metadata_json": {
            "method": request.method,
            "status_code": status_code,
        },
        "created_at": datetime.now(tz=UTC).isoformat(),
    }
