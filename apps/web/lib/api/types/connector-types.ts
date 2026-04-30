import type {
  ConnectorCredentialAuthKind,
  ConnectorStatus,
  ConnectorType,
  SyncJobDisplayStatus,
  SyncJobStatus,
} from "./common-types";

export type ConnectorCredentialRecord = {
  auth_kind: ConnectorCredentialAuthKind | string;
  env_ref: string | null;
  has_value: boolean;
  created_at: string;
  rotated_at: string | null;
};

export type ConnectorPluginConfigFieldRecord = {
  key: string;
  input_name: string;
  label: string | null;
  input_type: "text" | "string_list" | string;
  placeholder: string | null;
  help_text: string | null;
  required: boolean;
  required_group: string | null;
  show_in_create: boolean;
  show_in_edit: boolean;
};

export type ConnectorPluginAuthRecord = {
  kind: "none" | "credential" | "oauth" | string;
  connect_label: string | null;
  reconnect_label: string | null;
  connect_after_create: boolean;
};

export type ConnectorPluginActionRecord = {
  key: string;
  label: string;
  description: string | null;
};

export type ConnectorPluginResourceRecord = {
  key: string;
  label: string;
  description: string | null;
};

export type ConnectorPluginRecord = {
  plugin_id: ConnectorType | string;
  // Catalog entries still report the backing connector type because connector
  // records and retrieval state are persisted against those domain ids.
  connector_type: ConnectorType;
  label: string;
  supports_rag: boolean;
  supports_mcp_actions: boolean;
  status: string;
  supported_auth_kinds: string[];
  config_fields: ConnectorPluginConfigFieldRecord[];
  auth: ConnectorPluginAuthRecord;
  actions: ConnectorPluginActionRecord[];
  resources: ConnectorPluginResourceRecord[];
  extra: Record<string, unknown>;
};

export type ConnectorPluginAuthStartRecord = {
  authorization_url: string;
  state: string;
};

export type SyncJobRecord = {
  id: string;
  connector_id: string;
  status: SyncJobStatus;
  cursor_token: string | null;
  stats_json: Record<string, unknown>;
  error_message: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
  display_status: SyncJobDisplayStatus;
  is_stale: boolean;
  last_progress_at: string | null;
  progress_document_count: number;
  progress_chunk_count: number;
  progress_processed_batch_count: number;
  progress_phase: string | null;
  progress_message: string | null;
};

export type ConnectorHealthRecord = {
  sync_state_cursor_token: string | null;
  sync_state_source_cursor: Record<string, unknown> | null;
  plugin_health: Record<string, unknown>;
  last_success_at: string | null;
  last_failure_at: string | null;
  last_failure_message: string | null;
  last_completed_job_status: SyncJobStatus | null;
  queued_job_count: number;
  running_job_count: number;
  stale_running_job_count: number;
  backlog_job_count: number;
  oldest_backlog_job_at: string | null;
  oldest_backlog_age_minutes: number | null;
  backlog_age_band: string | null;
  latest_running_job_last_progress_at: string | null;
  consecutive_failure_count: number;
  latest_cursor_strategy: string | null;
  latest_removed_document_count: number;
  latest_out_of_scope_count: number;
  latest_ambiguous_scope_count: number;
  latest_ambiguous_acl_count: number;
  latest_acl_hidden_count: number;
  attention_reasons: string[];
  is_healthy: boolean;
};

export type ConnectorRecord = {
  id: string;
  // Connector type remains the persistent source-domain identifier even though
  // auth/actions/admin UI now also expose plugin ids.
  connector_type: ConnectorType;
  plugin_id: string;
  name: string;
  status: ConnectorStatus;
  config_json: Record<string, unknown>;
  has_credentials: boolean;
  credential: ConnectorCredentialRecord | null;
  plugin?: ConnectorPluginRecord | null;
  health: ConnectorHealthRecord;
  latest_sync_job: SyncJobRecord | null;
  recent_sync_jobs: SyncJobRecord[];
  updated_at: string;
};

export type GoogleDriveFolderMutationRecord = {
  connector: Omit<ConnectorRecord, "recent_sync_jobs">;
  sync_job: SyncJobRecord | null;
};

export type GoogleDriveFolderRecord = {
  folder_id: string;
  name: string | null;
  web_view_link: string | null;
  drive_id: string | null;
};

export type WorkerDrainSummaryRecord = {
  max_runs: number | null;
  processed_runs: number | null;
  succeeded_runs: number | null;
  failed_runs: number | null;
  total_document_count: number | null;
  total_chunk_count: number | null;
  total_fetch_seconds: number | null;
  total_normalize_seconds: number | null;
  total_embed_seconds: number | null;
  total_db_write_seconds: number | null;
  total_cleanup_seconds: number | null;
  bottleneck_stage: string | null;
  bottleneck_seconds: number | null;
  idle_polls: number | null;
  last_job_status: string | null;
  last_job_id: string | null;
  claimed_job_count: number | null;
  claimed_job_ids: string[];
  processed_connector_types: string[];
  max_runs_reached: boolean | null;
  duration_seconds: number | null;
  started_at: string | null;
  completed_at: string | null;
  failed_at: string | null;
  error: string | null;
};

export type WorkerDrainEventRecord = {
  id: string;
  event_name: "worker.drain.completed" | "worker.drain.failed";
  severity: "info" | "warning" | "error" | "security" | string;
  request_id: string | null;
  target_id: string;
  metadata_json: Record<string, unknown>;
  summary: WorkerDrainSummaryRecord;
  created_at: string;
};

export type WorkerDrainTriggerRecord = {
  event_name: "worker.drain.requested";
  severity: string;
  request_id: string | null;
  target_id: string;
  summary: WorkerDrainSummaryRecord;
  created_at: string;
};
