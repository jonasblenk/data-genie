from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class CreateApprovalRequest(BaseModel):
    connector_id: str
    session_id: str | None = None
    tool_name: str = Field(min_length=1, max_length=128)
    request_payload: dict[str, object]


class DecisionRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


class UpdateApprovalRequest(BaseModel):
    request_payload: dict[str, object]


class ApprovalRecord(BaseModel):
    id: str
    session_id: str | None
    requested_by_user_id: str | None
    status: str
    tool_name: str
    connector_id: str | None = None
    plugin_id: str | None = None
    plugin_label: str | None = None
    request_payload_json: dict[str, object]
    result_payload_json: dict[str, object]
    approved_by_user_id: str | None
    approved_at: datetime | None
    executed_at: datetime | None
    error_message: str | None
    created_at: datetime


class ApprovalConnectorRecord(BaseModel):
    id: str
    plugin_id: str
    plugin_label: str
    name: str
    status: str
    has_credentials: bool
    workspace_connector_ready: bool = False
    user_auth_ready: bool = False
    user_auth_status: str = "missing"
    user_auth_display_name: str | None = None
    user_auth_last_verified_at: datetime | None = None
