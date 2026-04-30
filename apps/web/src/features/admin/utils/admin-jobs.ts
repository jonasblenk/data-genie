import { getBrowserLocales } from "@/lib/utils";
import type { ConnectorRecord, SyncJobRecord } from "@/lib/api";
import type { Locale } from "@/lib/i18n";

import type { ConnectorJobRow } from "../types";

export function buildRecentJobRows(connectors: ConnectorRecord[]): ConnectorJobRow[] {
  return connectors
    .flatMap((connector) =>
      connector.recent_sync_jobs.map((job) => ({
        connectorId: connector.id,
        connectorName: connector.name,
        connectorType: connector.connector_type,
        connectorLabel: connector.plugin?.label ?? connector.plugin_id,
        job,
      })),
    )
    .sort((left, right) => {
      const leftTimestamp = getJobTimestampValue(left.job);
      const rightTimestamp = getJobTimestampValue(right.job);
      return new Date(rightTimestamp).getTime() - new Date(leftTimestamp).getTime();
    })
    .slice(0, 12);
}

export function formatJobRiskSummary(job: Pick<SyncJobRecord, "stats_json">) {
  const segments: string[] = [];
  const removedCount = getJobMetric(job, "removed_document_count");
  const outOfScopeCount = getJobMetric(job, "out_of_scope_count");
  const ambiguousScopeCount = getJobMetric(job, "ambiguous_scope_count");
  const ambiguousAclCount = getJobMetric(job, "ambiguous_acl_count");
  const hiddenAclCount = getJobMetric(job, "acl_hidden_count");

  if (removedCount !== "0") {
    segments.push(`removed=${removedCount}`);
  }
  if (outOfScopeCount !== "0") {
    segments.push(`scope_out=${outOfScopeCount}`);
  }
  if (ambiguousScopeCount !== "0") {
    segments.push(`scope_ambiguous=${ambiguousScopeCount}`);
  }
  if (ambiguousAclCount !== "0") {
    segments.push(`acl_ambiguous=${ambiguousAclCount}`);
  }
  if (hiddenAclCount !== "0") {
    segments.push(`acl_hidden=${hiddenAclCount}`);
  }
  const cursorSummary = getJobCursorStateSummary(job);
  if (cursorSummary) {
    segments.push(cursorSummary);
  }
  return segments.join(" · ");
}

export function formatSyncTimestamp(
  latestSyncJob: Pick<
    SyncJobRecord,
    "created_at" | "started_at" | "finished_at" | "display_status" | "last_progress_at"
  > | null,
  _locale: Locale,
  emptyValue: string,
) {
  if (!latestSyncJob) {
    return emptyValue;
  }

  return formatDateTime(getJobTimestampValue(latestSyncJob));
}

export function formatDateTime(value: string, _locale?: Locale | string) {
  return new Intl.DateTimeFormat(getBrowserLocales(), {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

export function formatJobDuration(
  job: Pick<SyncJobRecord, "started_at" | "finished_at" | "display_status" | "last_progress_at">,
): string | null {
  if (!job.started_at) return null;
  const endTimestamp = job.finished_at ?? (job.display_status === "queued" ? null : job.last_progress_at ?? job.started_at);
  if (!endTimestamp) return null;
  const ms = new Date(endTimestamp).getTime() - new Date(job.started_at).getTime();
  if (ms < 0) return null;
  const totalSeconds = Math.floor(ms / 1000);
  if (totalSeconds < 60) return `${totalSeconds}s`;
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return seconds > 0 ? `${minutes}m ${seconds}s` : `${minutes}m`;
}

export function getJobBadgeVariant(status: SyncJobRecord["display_status"] | SyncJobRecord["status"]) {
  if (status === "running" || status === "stopping") {
    return "running" as const;
  }

  if (status === "succeeded") {
    return "success" as const;
  }

  if (status === "stale" || status === "failed" || status === "cancelled") {
    return "outline" as const;
  }

  return "secondary" as const;
}

export function getJobMetric(
  job: Pick<SyncJobRecord, "stats_json">,
  key:
    | "document_count"
    | "chunk_count"
    | "removed_document_count"
    | "out_of_scope_count"
    | "ambiguous_scope_count"
    | "ambiguous_acl_count"
    | "acl_hidden_count",
) {
  const value = job.stats_json[key];
  return typeof value === "number" ? String(value) : "0";
}

export function getDisplayedJobMetric(
  job: Pick<
    SyncJobRecord,
    "display_status" | "progress_document_count" | "progress_chunk_count" | "stats_json"
  >,
  key: "document_count" | "chunk_count",
) {
  if (job.display_status === "running" || job.display_status === "stale" || job.display_status === "stopping") {
    return key === "document_count"
      ? String(job.progress_document_count)
      : String(job.progress_chunk_count);
  }
  return getJobMetric(job, key);
}

export function getJobTimestampValue(
  job: Pick<SyncJobRecord, "created_at" | "started_at" | "finished_at" | "display_status" | "last_progress_at">,
) {
  if (job.display_status === "queued") {
    return job.created_at;
  }
  if (job.display_status === "running" || job.display_status === "stale" || job.display_status === "stopping") {
    return job.last_progress_at ?? job.started_at ?? job.created_at;
  }
  return job.finished_at ?? job.last_progress_at ?? job.started_at ?? job.created_at;
}

export function isStoppableJob(job: Pick<SyncJobRecord, "display_status">) {
  return job.display_status === "queued" || job.display_status === "running" || job.display_status === "stale";
}

export function isStoppingJob(job: Pick<SyncJobRecord, "display_status">) {
  return job.display_status === "stopping";
}

function getJobCursorStateSummary(job: Pick<SyncJobRecord, "stats_json">) {
  const persistedCursorState = job.stats_json.cursor_state_persisted;
  if (isRecord(persistedCursorState)) {
    return formatSourceCursorSummary(persistedCursorState);
  }

  const usedCursorState = job.stats_json.cursor_state_used;
  if (isRecord(usedCursorState)) {
    return formatSourceCursorSummary(usedCursorState);
  }

  return null;
}

export function formatSourceCursorSummary(value: Record<string, unknown> | null) {
  if (!value) {
    return null;
  }

  const kind = typeof value.kind === "string" ? value.kind : null;
  if (!kind) {
    return JSON.stringify(value);
  }

  if (kind === "jira.updated_at") {
    return joinCursorSegments([
      kind,
      formatCursorSegment("updated_after", value.updated_after),
      formatStringArraySegment("project_keys", value.project_keys),
    ]);
  }

  if (kind === "google_drive.change_token") {
    return joinCursorSegments([
      kind,
      formatCursorSegment("start_page_token", value.start_page_token),
      formatCursorSegment("drive_scope", value.drive_scope),
      formatCursorSegment("drive_id", value.drive_id),
      formatStringArraySegment("folder_ids", value.folder_ids),
    ]);
  }

  if (kind === "google_drive.modified_time") {
    return joinCursorSegments([
      kind,
      formatCursorSegment("modified_time_after", value.modified_time_after),
      formatCursorSegment("drive_scope", value.drive_scope),
      formatCursorSegment("drive_id", value.drive_id),
      formatStringArraySegment("folder_ids", value.folder_ids),
    ]);
  }

  return JSON.stringify(value);
}

export function joinCursorSegments(values: Array<string | null>) {
  return values.filter((value): value is string => Boolean(value)).join(" · ");
}

export function formatCursorSegment(label: string, value: unknown) {
  return typeof value === "string" && value ? `${label}=${value}` : null;
}

export function formatStringArraySegment(label: string, value: unknown) {
  if (!Array.isArray(value)) {
    return null;
  }

  const items = value.filter((entry): entry is string => typeof entry === "string" && entry.length > 0);
  return items.length > 0 ? `${label}=${items.join(",")}` : `${label}=[]`;
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}
