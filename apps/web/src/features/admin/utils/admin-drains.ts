import { getBrowserLocales } from "@/lib/utils";
import type { Dictionary } from "@/lib/i18n";
import type { WorkerDrainEventRecord } from "@/lib/api";

export function getWorkerDrainMetric(
  drain: Pick<WorkerDrainEventRecord, "summary">,
  key: "processed_runs" | "failed_runs" | "total_document_count" | "total_chunk_count",
) {
  const value = drain.summary[key];
  return typeof value === "number" ? String(value) : "0";
}

export function getWorkerDrainConnectorTypes(drain: Pick<WorkerDrainEventRecord, "summary">) {
  return drain.summary.processed_connector_types.join(", ");
}

export function getWorkerDrainClaimedJobs(drain: Pick<WorkerDrainEventRecord, "summary">) {
  const count = drain.summary.claimed_job_count;
  const ids = drain.summary.claimed_job_ids;
  if (typeof count === "number" && ids.length > 0) {
    return `${count} · ${ids.join(", ")}`;
  }
  if (typeof count === "number") {
    return String(count);
  }
  return ids.join(", ");
}

export function getWorkerDrainRuntimeSummary(
  drain: Pick<WorkerDrainEventRecord, "summary">,
  labels: Dictionary["connectorsPage"]["workerDrains"],
) {
  const segments: string[] = [];
  if (typeof drain.summary.duration_seconds === "number") {
    segments.push(labels.durationValue.replace("{seconds}", drain.summary.duration_seconds.toFixed(3)));
  }
  if (typeof drain.summary.idle_polls === "number") {
    segments.push(labels.idlePollsValue.replace("{count}", String(drain.summary.idle_polls)));
  }
  if (typeof drain.summary.max_runs_reached === "boolean") {
    segments.push(drain.summary.max_runs_reached ? labels.limitReached : labels.limitNotReached);
  }
  if (typeof drain.summary.total_fetch_seconds === "number") {
    segments.push(`fetch=${drain.summary.total_fetch_seconds.toFixed(3)}s`);
  }
  if (typeof drain.summary.total_embed_seconds === "number") {
    segments.push(`embed=${drain.summary.total_embed_seconds.toFixed(3)}s`);
  }
  if (typeof drain.summary.total_db_write_seconds === "number") {
    segments.push(`db=${drain.summary.total_db_write_seconds.toFixed(3)}s`);
  }
  if (drain.summary.bottleneck_stage) {
    const bottleneckSeconds =
      typeof drain.summary.bottleneck_seconds === "number"
        ? `${drain.summary.bottleneck_seconds.toFixed(3)}s`
        : "n/a";
    segments.push(`bottleneck=${drain.summary.bottleneck_stage}:${bottleneckSeconds}`);
  }
  return segments.join(" · ");
}

export function getWorkerDrainBadgeVariant(drain: Pick<WorkerDrainEventRecord, "event_name" | "severity">) {
  if (drain.event_name === "worker.drain.failed" || drain.severity === "error") {
    return "outline" as const;
  }
  if (drain.severity === "warning") {
    return "secondary" as const;
  }
  return "default" as const;
}

export function getWorkerDrainLabel(
  drain: Pick<WorkerDrainEventRecord, "event_name" | "severity">,
  labels: Dictionary["connectorsPage"]["workerDrains"],
) {
  if (drain.event_name === "worker.drain.failed") {
    return labels.failed;
  }
  if (drain.severity === "warning") {
    return labels.warning;
  }
  return labels.completed;
}

function formatDateTime(value: string, _locale?: string) {
  return new Intl.DateTimeFormat(getBrowserLocales(), {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}
