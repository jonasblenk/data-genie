import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  Clock,
  RefreshCw,
  TriangleAlert,
  XCircle,
} from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { WorkerDrainEventRecord } from "@/lib/api";
import { cn, getBrowserLocales } from "@/lib/utils";

import { useAdminPageContext } from "../admin-context";
import { adminDashboardQueryKey } from "../hooks/admin-dashboard-query";
import {
  formatAttentionConnectorSummary,
  getAttentionReasonLabel,
} from "../utils/admin-format";
import {
  formatDateTime,
  formatJobDuration,
  formatJobRiskSummary,
  getDisplayedJobMetric,
  getJobBadgeVariant,
  getJobTimestampValue,
  isStoppableJob,
  isStoppingJob,
} from "../utils/admin-jobs";
import {
  getWorkerDrainBadgeVariant,
  getWorkerDrainClaimedJobs,
  getWorkerDrainConnectorTypes,
  getWorkerDrainLabel,
  getWorkerDrainMetric,
  getWorkerDrainRuntimeSummary,
} from "../utils/admin-drains";
import type { ConnectorJobRow } from "../types";

type JobFilter = "all" | "succeeded" | "failed" | "running";

// ─── Drain Run Row ────────────────────────────────────────────────────────────

function DrainRunRow({
  drain,
  locale,
  dict,
}: {
  drain: WorkerDrainEventRecord;
  locale: string;
  dict: ReturnType<typeof import("@/lib/i18n").getDictionary>;
}) {
  const [expanded, setExpanded] = useState(false);
  const variant = getWorkerDrainBadgeVariant(drain);
  const label = getWorkerDrainLabel(drain, dict.connectorsPage.workerDrains);
  const runtime = getWorkerDrainRuntimeSummary(drain, dict.connectorsPage.workerDrains);
  const claimed = getWorkerDrainClaimedJobs(drain);
  const connectors = getWorkerDrainConnectorTypes(drain);
  const docs = getWorkerDrainMetric(drain, "total_document_count");
  const isSuccess = variant === "default";
  const isFailed = drain.event_name === "worker.drain.failed";

  // Timing breakdown segments for the expanded row
  const timings = dict.connectorsPage.workerDrains.timings;
  const timingSegments: { label: string; value: string }[] = [];
  if (typeof drain.summary.total_fetch_seconds === "number") {
    timingSegments.push({ label: timings.fetch, value: `${drain.summary.total_fetch_seconds.toFixed(3)}s` });
  }
  if (typeof drain.summary.total_embed_seconds === "number") {
    timingSegments.push({ label: timings.embed, value: `${drain.summary.total_embed_seconds.toFixed(3)}s` });
  }
  if (typeof drain.summary.total_db_write_seconds === "number") {
    timingSegments.push({ label: timings.write, value: `${drain.summary.total_db_write_seconds.toFixed(3)}s` });
  }
  if (drain.summary.bottleneck_stage) {
    const secs =
      typeof drain.summary.bottleneck_seconds === "number"
        ? `${drain.summary.bottleneck_seconds.toFixed(3)}s`
        : "n/a";
    timingSegments.push({ label: timings.bottleneck, value: `${drain.summary.bottleneck_stage} · ${secs}` });
  }
  if (typeof drain.summary.idle_polls === "number") {
    timingSegments.push({ label: timings.idlePolls, value: String(drain.summary.idle_polls) });
  }
  if (drain.summary.error) {
    timingSegments.push({ label: timings.error, value: drain.summary.error });
  }

  return (
    <div className="border-b border-border/60 last:border-0">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center gap-3 px-5 py-3 text-left transition-colors hover:bg-muted/40"
      >
        {/* Status dot */}
        <span
          className={cn(
            "h-2 w-2 shrink-0 rounded-full",
            isSuccess ? "bg-green-500/60" : isFailed ? "bg-destructive" : "bg-amber-500",
          )}
        />
        {/* Label + timestamp */}
        <span className="flex-1 truncate text-sm font-medium text-foreground">{label}</span>
        <span className="shrink-0 text-xs text-muted-foreground">
          {formatDateTime(drain.created_at, locale === "de" ? "de" : "en")}
        </span>
        {/* Key metrics */}
        {runtime ? (
          <span className="shrink-0 font-mono text-xs text-muted-foreground">{runtime}</span>
        ) : null}
        {claimed ? (
          <span className="shrink-0 text-xs text-muted-foreground">{dict.connectorsPage.workerDrains.claimedJobsCount.replace("{count}", claimed)}</span>
        ) : null}
        {docs !== "0" ? (
          <span className="shrink-0 text-xs text-muted-foreground">{dict.connectorsPage.workerDrains.docsCount.replace("{count}", docs)}</span>
        ) : null}
        {/* Expand chevron — only when there's detail to show */}
        {timingSegments.length > 0 ? (
          <ChevronDown
            className={cn("h-3.5 w-3.5 shrink-0 text-muted-foreground transition-transform duration-150", expanded && "rotate-180")}
          />
        ) : null}
      </button>

      {/* Expanded timing breakdown */}
      {expanded && timingSegments.length > 0 ? (
        <div className="grid grid-cols-2 gap-x-6 gap-y-1.5 border-t border-border/40 bg-muted/25 px-5 py-3 sm:grid-cols-3 md:grid-cols-4">
          {timingSegments.map(({ label: segLabel, value }) => (
            <div key={segLabel}>
              <p className="text-[10px] font-medium uppercase tracking-widest text-muted-foreground">
                {segLabel}
              </p>
              <p className="mt-0.5 font-mono text-xs text-foreground">{value}</p>
            </div>
          ))}
          {connectors ? (
            <div className="col-span-full">
              <p className="text-[10px] font-medium uppercase tracking-widest text-muted-foreground">
                {dict.connectorsPage.workerDrains.timings.connectorTypes}
              </p>
              <p className="mt-0.5 font-mono text-xs text-foreground">{connectors}</p>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

// ─── Main Tab ─────────────────────────────────────────────────────────────────

export function AdminSyncTab({
  cancellingJobId,
  recentJobRows,
  isDraining,
  onCancelJob,
  onDrainWorkers,
}: {
  cancellingJobId: string | null;
  recentJobRows: ConnectorJobRow[];
  isDraining: boolean;
  onCancelJob: (connectorId: string, jobId: string) => void;
  onDrainWorkers: () => void;
}) {
  const { adminAccessRequired, data, dict, locale } = useAdminPageContext();
  const queryClient = useQueryClient();
  const ops = data.operationsSummary;
  const [jobFilter, setJobFilter] = useState<JobFilter>("all");
  const [isRefreshing, setIsRefreshing] = useState(false);

  async function handleRefresh() {
    setIsRefreshing(true);
    try {
      await queryClient.invalidateQueries({ queryKey: adminDashboardQueryKey });
    } finally {
      setIsRefreshing(false);
    }
  }

  const queryState = queryClient
    .getQueryCache()
    .findAll({ queryKey: adminDashboardQueryKey })[0]?.state;
  const lastRefreshedAt = queryState?.dataUpdatedAt
    ? new Intl.DateTimeFormat(getBrowserLocales(), {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      }).format(new Date(queryState.dataUpdatedAt))
    : null;

  // ── Health summary metrics ──────────────────────────────────────────────────
  const healthMetrics: {
    label: string;
    value: number;
    tone: "neutral" | "good" | "warning" | "critical";
  }[] = [
    {
      label: dict.connectorsPage.operations.metrics.healthyConnectors,
      value: ops.healthy_connectors,
      tone: ops.unhealthy_connectors === 0 ? "good" : "neutral",
    },
    {
      label: dict.connectorsPage.operations.metrics.unhealthyConnectors,
      value: ops.unhealthy_connectors,
      tone: ops.unhealthy_connectors === 0 ? "good" : "critical",
    },
    {
      label: dict.connectorsPage.operations.metrics.backlogConnectors,
      value: ops.connectors_with_backlog,
      tone: ops.connectors_with_backlog === 0 ? "good" : "warning",
    },
    {
      label: dict.connectorsPage.operations.metrics.failureConnectors,
      value: ops.connectors_with_consecutive_failures,
      tone: ops.connectors_with_consecutive_failures === 0 ? "good" : "critical",
    },
    {
      label: dict.connectorsPage.operations.metrics.stalledConnectors,
      value: ops.stalled_connectors,
      tone: ops.stalled_connectors === 0 ? "good" : "warning",
    },
    {
      label: dict.connectorsPage.operations.metrics.failedDrains,
      value: ops.recent_failed_drains,
      tone: ops.recent_failed_drains === 0 ? "good" : "critical",
    },
  ];

  // ── Attention board — grouped ───────────────────────────────────────────────
  const criticalConnectors = ops.attention_connectors.filter((c) =>
    c.attention_reasons.includes("consecutive_failures") ||
    c.attention_reasons.includes("repeated_failures") ||
    c.attention_reasons.includes("latest_run_failed"),
  );
  const warningConnectors = ops.attention_connectors.filter(
    (c) =>
      !criticalConnectors.includes(c) &&
      (c.attention_reasons.includes("stale_running_job") ||
        c.attention_reasons.includes("aging_backlog") ||
        c.attention_reasons.includes("stalled_backlog") ||
        c.attention_reasons.includes("queued_without_worker")),
  );
  const infoConnectors = ops.attention_connectors.filter(
    (c) => !criticalConnectors.includes(c) && !warningConnectors.includes(c),
  );

  // ── Job history filter ──────────────────────────────────────────────────────
  const filteredJobs = recentJobRows.filter((row) => {
    if (jobFilter === "all") return true;
    if (jobFilter === "succeeded") return row.job.status === "succeeded";
    if (jobFilter === "failed") return row.job.status === "failed";
    if (jobFilter === "running") {
      return row.job.display_status === "running" || row.job.display_status === "stale" || row.job.display_status === "stopping";
    }
    return true;
  });

  return (
    <div className="space-y-6">

      {/* ── 1. Operations card: metrics + drain control + run history ─────── */}
      <div className="app-shell-card overflow-hidden">

        {/* Header */}
        <div className="flex items-center justify-between gap-4 border-b border-border/60 px-5 py-4">
          <div>
            <p className="app-kicker">{dict.connectorsPage.operations.badge}</p>
            <h2 className="mt-0.5 text-base font-semibold text-foreground">
              {dict.connectorsPage.operations.title}
            </h2>
          </div>
          <div className="ml-auto flex items-center gap-3">
            {lastRefreshedAt ? (
              <span className="text-xs text-muted-foreground/70">
                {dict.connectorsPage.status.updatedAt.replace("{time}", lastRefreshedAt)}
              </span>
            ) : null}
            <button
              type="button"
              onClick={() => void handleRefresh()}
              disabled={isRefreshing}
              className="flex items-center gap-1.5 rounded-lg border border-border/60 px-2.5 py-1 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground disabled:opacity-30"
            >
              <RefreshCw className={cn("h-3.5 w-3.5", isRefreshing && "animate-spin")} />
              {dict.connectorsPage.status.refresh}
            </button>
          </div>
        </div>

        {/* Metrics bar */}
        <div className="grid grid-cols-3 divide-x divide-border/60 border-b border-border/60 sm:grid-cols-6">
          {healthMetrics.map(({ label, value, tone }) => (
            <div key={label} className="flex flex-col justify-center px-4 py-4">
              <p className="truncate text-[10px] font-medium uppercase tracking-widest text-muted-foreground">
                {label}
              </p>
              <p
                className={cn(
                  "mt-1 text-2xl font-bold tabular-nums",
                  tone === "neutral" && "text-foreground",
                  tone === "good" && (value === 0
                    ? "text-green-600/80 dark:text-green-500/60"
                    : "text-foreground"),
                  tone === "warning" && (value === 0
                    ? "text-green-600/80 dark:text-green-500/60"
                    : "text-amber-600"),
                  tone === "critical" && (value === 0
                    ? "text-green-600/80 dark:text-green-500/60"
                    : "text-destructive"),
                )}
              >
                {value}
              </p>
            </div>
          ))}
        </div>

        {/* Drain status + run history */}
        <div className="grid divide-y divide-border/60 xl:grid-cols-[22rem_1fr] xl:divide-x xl:divide-y-0">

          {/* Left: worker control */}
          <div className="flex flex-col gap-4 bg-linear-to-b from-muted/25 to-transparent p-5 xl:border-r xl:border-border/60">
            <div>
              <p className="app-kicker">{dict.connectorsPage.workerDrains.title}</p>
              <h3 className="mt-1 text-sm font-semibold text-foreground">
                {dict.connectorsPage.operations.latestRunLabel}
              </h3>
            </div>
            {ops.most_recent_drain_at ? (
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <Clock className="h-3.5 w-3.5 shrink-0" />
                <span>
                  {dict.connectorsPage.operations.latestDrain}:{" "}
                  {formatDateTime(ops.most_recent_drain_at, locale)}
                </span>
              </div>
            ) : (
              <p className="text-xs text-muted-foreground">{dict.connectorsPage.operations.noDrain}</p>
            )}
            {data.workerDrains.length > 0 ? (
              <div className="flex items-center gap-2">
                <span className="text-xs text-muted-foreground">{dict.connectorsPage.operations.latestRunLabel}:</span>
                <Badge variant={getWorkerDrainBadgeVariant(data.workerDrains[0])}>
                  {getWorkerDrainLabel(data.workerDrains[0], dict.connectorsPage.workerDrains)}
                </Badge>
              </div>
            ) : null}
            <div className="mt-auto pt-2">
              <Button
                type="button"
                disabled={adminAccessRequired || isDraining}
                onClick={onDrainWorkers}
                variant="outline"
                className="w-full justify-center gap-2"
              >
                <RefreshCw className={cn("h-3.5 w-3.5", isDraining && "animate-spin")} />
                {isDraining
                  ? dict.connectorsPage.operations.actions.drainInFlight
                  : dict.connectorsPage.operations.actions.drainNow}
              </Button>
            </div>
          </div>

          {/* Right: run history */}
          <div>
            <div className="border-b border-border/60 px-5 py-3">
              <h3 className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">
                {dict.connectorsPage.workerDrains.title}
              </h3>
            </div>
            <div className="divide-y divide-border/60">
              {data.workerDrains.length === 0 ? (
                <p className="px-5 py-5 text-sm text-muted-foreground">
                  {dict.connectorsPage.workerDrains.empty}
                </p>
              ) : (
                data.workerDrains.map((drain) => (
                  <DrainRunRow key={drain.id} drain={drain} locale={locale} dict={dict} />
                ))
              )}
            </div>
          </div>
        </div>
      </div>

      {/* ── 3. Attention board ────────────────────────────────────────────── */}
      <div className="app-shell-card overflow-hidden">
        <div className="flex items-center justify-between gap-4 border-b border-border/60 px-5 py-4">
          <div>
            <h3 className="text-sm font-semibold text-foreground">
              {dict.connectorsPage.operations.attentionTitle}
            </h3>
          </div>
          {ops.attention_connectors.length > 0 ? (
            <span className="shrink-0 rounded-full bg-destructive/10 px-2.5 py-0.5 text-xs font-semibold text-destructive">
              {ops.attention_connectors.length}
            </span>
          ) : null}
        </div>

        {ops.attention_connectors.length === 0 ? (
          /* All-clear empty state */
          <div className="flex flex-col items-center justify-center gap-3 px-5 py-10 text-center">
            <div className="flex h-12 w-12 items-center justify-center rounded-full bg-muted">
              <CheckCircle2 className="h-6 w-6 text-green-600/70 dark:text-green-500/55" />
            </div>
            <p className="font-medium text-foreground">{dict.connectorsPage.operations.empty}</p>
          </div>
        ) : (
          <div className="divide-y divide-border/60">
            {/* Critical tier */}
            {criticalConnectors.length > 0 ? (
              <AttentionTier
                icon={<XCircle className="h-3.5 w-3.5" />}
                tone="critical"
                label={dict.connectorsPage.operations.attentionTiers.critical}
                connectors={criticalConnectors}
                dict={dict}
              />
            ) : null}
            {/* Warning tier */}
            {warningConnectors.length > 0 ? (
              <AttentionTier
                icon={<TriangleAlert className="h-3.5 w-3.5" />}
                tone="warning"
                label={dict.connectorsPage.operations.attentionTiers.warning}
                connectors={warningConnectors}
                dict={dict}
              />
            ) : null}
            {/* Info tier */}
            {infoConnectors.length > 0 ? (
              <AttentionTier
                icon={<AlertTriangle className="h-3.5 w-3.5" />}
                tone="info"
                label={dict.connectorsPage.operations.attentionTiers.advisory}
                connectors={infoConnectors}
                dict={dict}
              />
            ) : null}
          </div>
        )}
      </div>

      {/* ── 4. Job history ────────────────────────────────────────────────── */}
      <div className="app-shell-card overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border/60 px-5 py-4">
          <div>
            <h3 className="text-sm font-semibold text-foreground">
              {dict.connectorsPage.history.title}
            </h3>
          </div>
          {/* Filter pills */}
          <div
            className="flex flex-wrap gap-1 rounded-full p-1"
            role="group"
            aria-label="Filter jobs"
          >
            {(["all", "succeeded", "failed", "running"] as JobFilter[]).map((f) => (
              <button
                key={f}
                type="button"
                onClick={() => setJobFilter(f)}
                className={cn(
                  "rounded-full border border-transparent px-3 py-1 text-xs font-medium transition-[background-color,border-color,color,box-shadow] duration-150",
                  jobFilter === f
                    ? "border-primary/20 bg-primary/12 text-primary shadow-[0_8px_20px_-18px_hsl(var(--primary))]"
                    : "text-muted-foreground hover:bg-secondary/80 hover:text-foreground",
                )}
              >
                <span>{dict.connectorsPage.history.filters[f]}</span>
                {f === "failed" && ops.recent_failed_drains > 0 ? (
                  <span className="ml-1.5 tabular-nums opacity-70">
                    {recentJobRows.filter((r) => r.job.status === "failed").length}
                  </span>
                ) : null}
              </button>
            ))}
          </div>
        </div>

        {filteredJobs.length === 0 ? (
          <div className="px-5 py-8 text-center text-sm text-muted-foreground">
            {dict.connectorsPage.history.empty}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border/60">
                  {[
                    dict.connectorsPage.tables.jobs.connector,
                    dict.connectorsPage.tables.jobs.status,
                    dict.connectorsPage.tables.jobs.updated,
                    dict.connectorsPage.tables.jobs.duration,
                    dict.connectorsPage.tables.jobs.documents,
                  ].map((h) => (
                    <th
                      key={h}
                      className="px-4 py-3 text-left text-[11px] font-medium uppercase tracking-wider text-muted-foreground"
                    >
                      {h}
                    </th>
                  ))}
                  <th className="w-8 px-2 py-3" />
                </tr>
              </thead>
              <tbody>
                {filteredJobs.map((row) => (
                  <JobHistoryRow
                    key={row.job.id}
                    cancellingJobId={cancellingJobId}
                    row={row}
                    locale={locale}
                    dict={dict}
                    onCancelJob={onCancelJob}
                  />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

// ─── Attention Tier ───────────────────────────────────────────────────────────

function AttentionTier({
  icon,
  tone,
  label,
  connectors,
  dict,
}: {
  icon: React.ReactNode;
  tone: "critical" | "warning" | "info";
  label: string;
  connectors: import("@/lib/api").OperationsAttentionConnectorRecord[];
  dict: ReturnType<typeof import("@/lib/i18n").getDictionary>;
}) {
  const { data } = useAdminPageContext();
  const pluginLabelByPluginId = new Map(
    data.plugins.map((plugin) => [String(plugin.plugin_id), plugin.label] as const),
  );
  return (
    <div>
      {/* Tier header */}
      <div
        className={cn(
          "flex items-center gap-2 px-5 py-2.5",
          tone === "critical" && "text-destructive",
          tone === "warning" && "text-amber-600",
          tone === "info" && "text-muted-foreground",
        )}
      >
        {icon}
        <span className="text-[11px] font-semibold uppercase tracking-widest">{label}</span>
        <span className="ml-auto text-[11px] font-medium opacity-70">{connectors.length}</span>
      </div>
      {/* Connector rows */}
      {connectors.map((connector) => {
        const summary = formatAttentionConnectorSummary(connector, dict.connectorsPage.operations);
        return (
          <div
            key={connector.connector_id}
            className={cn(
              "flex items-start gap-3 border-b border-border/40 px-5 py-3.5 last:border-0",
              tone === "critical" && "border-l-2 border-l-destructive/50",
              tone === "warning" && "border-l-2 border-l-amber-500/50",
              tone === "info" && "border-l-2 border-l-border",
            )}
          >
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <p className="text-sm font-medium text-foreground">{connector.name}</p>
                <Badge variant="outline" className="text-[11px]">
                  {dict.statuses[connector.status]}
                </Badge>
                <Badge variant="secondary" className="text-[11px]">
                  {pluginLabelByPluginId.get(connector.plugin_id) ?? connector.plugin_id}
                </Badge>
              </div>
              <div className="mt-1.5 flex flex-wrap gap-1">
                {connector.attention_reasons.map((reason) => (
                  <span
                    key={`${connector.connector_id}-${reason}`}
                    className={cn(
                      "inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium",
                      tone === "critical" && "bg-muted text-destructive",
                      tone === "warning" && "bg-muted text-amber-600",
                      tone === "info" && "bg-muted text-muted-foreground",
                    )}
                  >
                    {getAttentionReasonLabel(reason, dict.connectorsPage.operations.reasons)}
                  </span>
                ))}
              </div>
              {summary ? (
                <p className="mt-1.5 font-mono text-[11px] text-muted-foreground">{summary}</p>
              ) : null}
            </div>
          </div>
        );
      })}
    </div>
  );
}

// ─── Job History Row ──────────────────────────────────────────────────────────

function JobHistoryRow({
  cancellingJobId,
  row,
  locale,
  dict,
  onCancelJob,
}: {
  cancellingJobId: string | null;
  row: ConnectorJobRow;
  locale: string;
  dict: ReturnType<typeof import("@/lib/i18n").getDictionary>;
  onCancelJob: (connectorId: string, jobId: string) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const riskSummary = formatJobRiskSummary(row.job);
  const stopping = cancellingJobId === row.job.id || isStoppingJob(row.job);
  const canStop = isStoppableJob(row.job);

  return (
    <>
      <tr className="border-b border-border/50 transition-colors hover:bg-muted/30 last:border-0">
        <td className="px-4 py-3">
          <p className="font-medium text-foreground">{row.connectorName}</p>
          <p className="text-xs text-muted-foreground">
            {row.connectorLabel}
          </p>
        </td>
        <td className="px-4 py-3">
          <Badge variant={getJobBadgeVariant(row.job.display_status)}>
            {dict.statuses[row.job.display_status]}
          </Badge>
        </td>
        <td className="px-4 py-3 text-muted-foreground">
          {formatDateTime(getJobTimestampValue(row.job), locale === "de" ? "de" : "en")}
          {row.job.progress_phase ? (
            <p className="mt-1 text-xs text-muted-foreground/80">{row.job.progress_phase}</p>
          ) : null}
        </td>
        <td className="px-4 py-3 tabular-nums text-muted-foreground">
          {formatJobDuration(row.job) ?? "—"}
        </td>
        <td className="px-4 py-3 tabular-nums text-muted-foreground">
          {getDisplayedJobMetric(row.job, "document_count")}
        </td>
        <td className="px-2 py-3">
          <div className="flex items-center justify-end gap-1">
            {(canStop || stopping) ? (
              <Button
                type="button"
                variant="outline"
                className="h-8 px-2.5 text-xs"
                disabled={stopping || !canStop}
                onClick={() => onCancelJob(row.connectorId, row.job.id)}
              >
                {stopping ? dict.connectorsPage.history.stopping : dict.connectorsPage.history.stop}
              </Button>
            ) : null}
            {riskSummary ? (
              <button
                type="button"
                onClick={() => setExpanded((v) => !v)}
                aria-label="Toggle risk detail"
                className="rounded p-1 text-muted-foreground transition-colors hover:text-foreground"
              >
                <ChevronDown
                  className={cn("h-3.5 w-3.5 transition-transform duration-150", expanded && "rotate-180")}
                />
              </button>
            ) : null}
          </div>
        </td>
      </tr>
      {expanded && riskSummary ? (
        <tr className="border-b border-border/40 bg-muted/20">
          <td colSpan={6} className="px-4 py-2.5">
            <p className="font-mono text-[11px] text-muted-foreground">{riskSummary}</p>
          </td>
        </tr>
      ) : null}
    </>
  );
}
