import type { ConnectorStatus, ConnectorType, SyncJobStatus } from "./common-types";

type SearchCitationRecord = {
  document_id: string;
  chunk_id: string;
  connector_type: ConnectorType;
  title: string;
  source_url: string | null;
  citation_text: string | null;
  path?: string | null;
};

export type SearchResultRecord = {
  score: number;
  snippet: string;
  citation: SearchCitationRecord;
};

export type OperationsAttentionConnectorRecord = {
  connector_id: string;
  name: string;
  plugin_id: string;
  connector_type: ConnectorType;
  status: ConnectorStatus;
  attention_reasons: string[];
  backlog_age_band: string | null;
  oldest_backlog_age_minutes: number | null;
  consecutive_failure_count: number;
  latest_sync_job_status: SyncJobStatus | null;
  latest_removed_document_count: number;
  latest_ambiguous_scope_count: number;
  latest_ambiguous_acl_count: number;
  latest_acl_hidden_count: number;
  plugin_health?: Record<string, unknown>;
};

export type OperationsSummaryRecord = {
  total_connectors: number;
  healthy_connectors: number;
  unhealthy_connectors: number;
  connectors_with_backlog: number;
  connectors_with_running_jobs: number;
  connectors_with_consecutive_failures: number;
  stalled_connectors: number;
  connectors_with_acl_gaps: number;
  connectors_with_scope_gaps: number;
  connectors_with_fail_closed_removals: number;
  recent_warning_drains: number;
  recent_failed_drains: number;
  most_recent_drain_at: string | null;
  attention_connectors: OperationsAttentionConnectorRecord[];
};
