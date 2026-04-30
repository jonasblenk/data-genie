import type { Dictionary } from "@/lib/i18n";
import type { OperationsSummaryRecord } from "@/lib/api";

export function formatIdentityProvider(
  provider: string,
  labels: Dictionary["connectorsPage"]["users"]["providers"],
) {
  return labels[provider as keyof typeof labels] ?? provider;
}

export function getAttentionReasonLabel(
  reason: string,
  labels: Dictionary["connectorsPage"]["operations"]["reasons"],
) {
  return labels[reason as keyof typeof labels] ?? reason;
}

export function formatAttentionConnectorSummary(
  connector: OperationsSummaryRecord["attention_connectors"][number],
  labels: Dictionary["connectorsPage"]["operations"],
) {
  const segments: string[] = [];
  if (typeof connector.oldest_backlog_age_minutes === "number") {
    segments.push(
      labels.backlogAgeValue.replace("{minutes}", String(connector.oldest_backlog_age_minutes)),
    );
  }
  if (connector.backlog_age_band) {
    segments.push(labels.backlogBandValue.replace("{band}", connector.backlog_age_band));
  }
  if (connector.latest_sync_job_status) {
    segments.push(labels.latestJobValue.replace("{status}", connector.latest_sync_job_status));
  }
  if (connector.consecutive_failure_count > 0) {
    segments.push(
      labels.failureCountValue.replace("{count}", String(connector.consecutive_failure_count)),
    );
  }
  if (connector.latest_ambiguous_scope_count > 0) {
    segments.push(`scope_gaps=${connector.latest_ambiguous_scope_count}`);
  }
  if (connector.latest_ambiguous_acl_count > 0 || connector.latest_acl_hidden_count > 0) {
    segments.push(
      `acl_gaps=${connector.latest_ambiguous_acl_count + connector.latest_acl_hidden_count}`,
    );
  }
  if (connector.latest_removed_document_count > 0) {
    segments.push(`removed=${connector.latest_removed_document_count}`);
  }
  return segments.join(" · ");
}