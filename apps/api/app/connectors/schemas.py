from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import ConfigDict, Field
from app.common.schemas import CompatBaseModel as BaseModel

from app.db.models import ConnectorStatus, SyncJobStatus
from data_genie_plugin_base import ConnectorType


class ConnectorCredentialInput(BaseModel):
    auth_kind: str = Field(min_length=1, max_length=64)
    env_ref: str | None = Field(default=None, min_length=1, max_length=8192)
    value: str | None = Field(default=None, min_length=1, max_length=32768)


class ConnectorCredentialSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    auth_kind: str
    env_ref: str | None = None
    has_value: bool = False
    created_at: datetime
    rotated_at: datetime | None


class ConnectorHealthSummary(BaseModel):
    sync_state_cursor_token: str | None = None
    sync_state_source_cursor: dict[str, Any] | None = None
    plugin_health: dict[str, Any] = Field(default_factory=dict)
    last_success_at: datetime | None = None
    last_failure_at: datetime | None = None
    last_failure_message: str | None = None
    last_completed_job_status: SyncJobStatus | None = None
    queued_job_count: int = 0
    running_job_count: int = 0
    stale_running_job_count: int = 0
    backlog_job_count: int = 0
    oldest_backlog_job_at: datetime | None = None
    oldest_backlog_age_minutes: int | None = None
    backlog_age_band: str | None = None
    latest_running_job_last_progress_at: datetime | None = None
    consecutive_failure_count: int = 0
    latest_cursor_strategy: str | None = None
    latest_removed_document_count: int = 0
    latest_fail_closed_removed_document_count: int = 0
    latest_out_of_scope_count: int = 0
    latest_ambiguous_scope_count: int = 0
    latest_ambiguous_acl_count: int = 0
    latest_acl_hidden_count: int = 0
    attention_reasons: list[str] = Field(default_factory=list)
    is_healthy: bool = False


class ConnectorPluginConfigFieldSummary(BaseModel):
    key: str
    input_name: str
    label: str | None = None
    input_type: str
    placeholder: str | None = None
    help_text: str | None = None
    required: bool = False
    required_group: str | None = None
    show_in_create: bool = True
    show_in_edit: bool = True


class ConnectorPluginAuthSummary(BaseModel):
    kind: str
    connect_label: str | None = None
    reconnect_label: str | None = None
    connect_after_create: bool = False


class ConnectorPluginActionSummary(BaseModel):
    key: str
    label: str
    description: str | None = None


class ConnectorPluginResourceSummary(BaseModel):
    key: str
    label: str
    description: str | None = None


class ConnectorPluginSummary(BaseModel):
    plugin_id: str
    connector_type: ConnectorType
    label: str
    supports_rag: bool
    supports_mcp_actions: bool
    status: str
    supported_auth_kinds: list[str] = Field(default_factory=list)
    config_fields: list[ConnectorPluginConfigFieldSummary] = Field(default_factory=list)
    auth: ConnectorPluginAuthSummary
    actions: list[ConnectorPluginActionSummary] = Field(default_factory=list)
    resources: list[ConnectorPluginResourceSummary] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)


class CreateConnectorRequest(BaseModel):
    plugin_id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=3, max_length=255)
    config_json: dict[str, Any] = Field(default_factory=dict)
    credential: ConnectorCredentialInput | None = None


class ConnectorPluginAuthStartRequest(BaseModel):
    redirect_uri: str = Field(min_length=1, max_length=1024)


class ConnectorPluginAuthStartResponse(BaseModel):
    authorization_url: str
    state: str


class ConnectorPluginAuthExchangeRequest(BaseModel):
    code: str = Field(min_length=1, max_length=4096)
    state: str = Field(min_length=1, max_length=4096)
    redirect_uri: str = Field(min_length=1, max_length=1024)


class ConnectorPluginActionRequest(BaseModel):
    payload: dict[str, Any] = Field(default_factory=dict)


class UserPluginConnectionSummary(BaseModel):
    plugin_id: str
    plugin_label: str
    connector_id: UUID
    connector_name: str
    connector_status: ConnectorStatus
    workspace_connector_ready: bool
    user_auth_ready: bool
    user_auth_status: str
    external_account_display_name: str | None = None
    external_account_email: str | None = None
    external_account_id: str | None = None
    last_verified_at: datetime | None = None


class PluginActorPrincipalSummary(BaseModel):
    principal_kind: str
    external_principal_id: str
    display_name: str | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    last_verified_at: datetime | None = None


class PluginActorIdentitySummary(BaseModel):
    connector_id: UUID
    user_id: UUID
    identity_kind: str
    external_user_id: str
    external_email: str | None = None
    display_name: str | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    last_verified_at: datetime | None = None
    principals: list[PluginActorPrincipalSummary] = Field(default_factory=list)


class UpdateConnectorRequest(BaseModel):
    name: str | None = Field(default=None, min_length=3, max_length=255)
    config_json: dict[str, Any] | None = None
    credential: ConnectorCredentialInput | None = None


class ConnectorSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    connector_type: ConnectorType
    plugin_id: str
    name: str
    status: ConnectorStatus
    config_json: dict[str, Any]
    created_by_user_id: UUID | None
    has_credentials: bool
    credential: ConnectorCredentialSummary | None = None
    plugin: ConnectorPluginSummary | None = None
    health: ConnectorHealthSummary
    latest_sync_job: "SyncJobSummary | None" = None
    created_at: datetime
    updated_at: datetime


class ConnectorCatalogEntry(ConnectorPluginSummary):
    pass


class ManualSyncRequest(BaseModel):
    cursor_token: str | None = Field(default=None, max_length=255)
    full_sync: bool = False


class SyncJobSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    connector_id: UUID
    status: SyncJobStatus
    triggered_by_user_id: UUID | None
    cursor_token: str | None
    stats_json: dict[str, Any]
    error_message: str | None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime
    display_status: str = "queued"
    is_stale: bool = False
    last_progress_at: datetime | None = None
    progress_document_count: int = 0
    progress_chunk_count: int = 0
    progress_processed_batch_count: int = 0
    progress_phase: str | None = None
    progress_message: str | None = None


class WorkerDrainSummary(BaseModel):
    max_runs: int | None = None
    processed_runs: int | None = None
    succeeded_runs: int | None = None
    failed_runs: int | None = None
    total_document_count: int | None = None
    total_chunk_count: int | None = None
    total_fetch_seconds: float | None = None
    total_normalize_seconds: float | None = None
    total_embed_seconds: float | None = None
    total_db_write_seconds: float | None = None
    total_cleanup_seconds: float | None = None
    bottleneck_stage: str | None = None
    bottleneck_seconds: float | None = None
    idle_polls: int | None = None
    last_job_status: str | None = None
    last_job_id: str | None = None
    claimed_job_count: int | None = None
    claimed_job_ids: list[str] = Field(default_factory=list)
    processed_connector_types: list[str] = Field(default_factory=list)
    max_runs_reached: bool | None = None
    duration_seconds: float | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    failed_at: datetime | None = None
    requeued_stale_job_ids: list[str] = Field(default_factory=list)
    stale_running_job_timeout_minutes: int | None = None
    error_type: str | None = None
    error: str | None = None


class WorkerDrainEventSummary(BaseModel):
    id: UUID
    event_name: str
    severity: str
    request_id: str | None
    target_id: str
    metadata_json: dict[str, Any]
    summary: WorkerDrainSummary
    created_at: datetime


class DrainWorkerRequest(BaseModel):
    max_runs: int = Field(default=1, ge=1, le=100)
    requeue_stale_running_jobs: bool = False


class OperationsAttentionConnectorSummary(BaseModel):
    connector_id: UUID
    name: str
    plugin_id: str
    connector_type: ConnectorType
    status: ConnectorStatus
    attention_reasons: list[str] = Field(default_factory=list)
    backlog_age_band: str | None = None
    oldest_backlog_age_minutes: int | None = None
    consecutive_failure_count: int = 0
    latest_sync_job_status: SyncJobStatus | None = None
    latest_removed_document_count: int = 0
    latest_fail_closed_removed_document_count: int = 0
    latest_ambiguous_scope_count: int = 0
    latest_ambiguous_acl_count: int = 0
    latest_acl_hidden_count: int = 0
    plugin_health: dict[str, Any] = Field(default_factory=dict)


class OperationsSummary(BaseModel):
    total_connectors: int = 0
    healthy_connectors: int = 0
    unhealthy_connectors: int = 0
    connectors_with_backlog: int = 0
    connectors_with_running_jobs: int = 0
    connectors_with_consecutive_failures: int = 0
    stalled_connectors: int = 0
    connectors_with_acl_gaps: int = 0
    connectors_with_scope_gaps: int = 0
    connectors_with_fail_closed_removals: int = 0
    recent_warning_drains: int = 0
    recent_failed_drains: int = 0
    most_recent_drain_at: datetime | None = None
    attention_connectors: list[OperationsAttentionConnectorSummary] = Field(default_factory=list)
