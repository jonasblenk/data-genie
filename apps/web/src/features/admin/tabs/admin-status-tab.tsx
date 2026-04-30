import { AlertTriangle, CheckCircle2, RefreshCw, WifiOff, XCircle } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";

import { cn, getBrowserLocales } from "@/lib/utils";

import { useAdminPageContext } from "../admin-context";
import { adminDashboardQueryKey } from "../hooks/admin-dashboard-query";

// ─── Status Dot ───────────────────────────────────────────────────────────────

function StatusDot({ status }: { status: "online" | "offline" | "forbidden" }) {
  return (
    <span className="relative flex h-2.5 w-2.5 shrink-0">
      {status === "online" && (
        <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-green-700 opacity-60" />
      )}
      <span
        className={cn(
          "relative inline-flex h-2.5 w-2.5 rounded-full",
          status === "online" && "bg-green-700",
          status === "offline" && "bg-destructive",
          status === "forbidden" && "bg-amber-500",
        )}
      />
    </span>
  );
}

// ─── Health Ring ──────────────────────────────────────────────────────────────

function HealthRing({ healthy, total }: { healthy: number; total: number }) {
  const r = 46;
  const cx = 56;
  const cy = 56;
  const circumference = 2 * Math.PI * r;
  const unhealthy = total - healthy;
  const ratio = total === 0 ? 1 : healthy / total;
  const arcLength = ratio * circumference;

  const color =
    total === 0
      ? "hsl(var(--muted-foreground))"
      : unhealthy === 0
        ? "hsl(var(--primary))"
          : "hsl(var(--destructive))";

  const textColor =
    total === 0
      ? "text-muted-foreground"
      : unhealthy === 0
        ? "text-primary"
          : "text-destructive";

  return (
    <div className="relative shrink-0" style={{ width: 112, height: 112 }}>
      <svg viewBox="0 0 112 112" className="w-full h-full -rotate-90" aria-hidden="true">
        <circle cx={cx} cy={cy} r={r} fill="none" stroke="hsl(var(--muted))" strokeWidth="12" />
        {total > 0 && (
          <circle
            cx={cx}
            cy={cy}
            r={r}
            fill="none"
            stroke={color}
            strokeWidth="12"
            strokeDasharray={`${arcLength} ${circumference - arcLength}`}
            strokeLinecap="round"
            style={{ transition: "stroke-dasharray 600ms ease" }}
          />
        )}
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className={cn("text-2xl font-bold tabular-nums leading-none", textColor)}>
          {healthy}
        </span>
        <span className="mt-1 text-[10px] font-medium uppercase tracking-widest text-muted-foreground">
          /{total}
        </span>
      </div>
    </div>
  );
}

// ─── Metric Cell ─────────────────────────────────────────────────────────────

type MetricTone = "neutral" | "good" | "warning" | "critical";

function MetricCell({
  label,
  value,
  tone,
  className,
}: {
  label: string;
  value: string;
  tone: MetricTone;
  className?: string;
}) {
  return (
    <div className={cn("px-5 py-4", className)}>
      <p className="app-kicker">{label}</p>
      <p
        className={cn(
          "mt-1.5 text-2xl font-bold tabular-nums",
          tone === "neutral" && "text-foreground",
          tone === "good" && "text-green-700 dark:text-green-700",
          tone === "warning" && "text-amber-600",
          tone === "critical" && "text-destructive",
        )}
      >
        {value}
      </p>
    </div>
  );
}

// ─── Attention Item ───────────────────────────────────────────────────────────

function AttentionItem({
  count,
  label,
  description,
  to,
  tone,
}: {
  count: number;
  label: string;
  description: string;
  to: string;
  tone: "warning" | "critical";
}) {
  if (count === 0) return null;

  return (
    <Link
      to={to}
      className={cn(
        "group flex items-center gap-4 rounded-xl border px-4 py-3.5 transition-colors",
        tone === "warning" && "border-amber-500/30 bg-amber-500/5 hover:bg-amber-500/10",
        tone === "critical" && "border-destructive/30 bg-destructive/5 hover:bg-destructive/10",
      )}
    >
      <div
        className={cn(
          "flex h-9 w-9 shrink-0 items-center justify-center rounded-lg",
          tone === "warning" && "bg-amber-500/15 text-amber-600",
          tone === "critical" && "bg-destructive/15 text-destructive",
        )}
      >
        {tone === "critical" ? (
          <XCircle className="h-4 w-4" />
        ) : (
          <AlertTriangle className="h-4 w-4" />
        )}
      </div>
      <div className="min-w-0 flex-1">
        <p className="text-sm font-semibold text-foreground">
          {count} {label}
        </p>
        <p className="text-xs leading-5 text-muted-foreground">{description}</p>
      </div>
      <span
        className={cn(
          "flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-bold transition-transform group-hover:translate-x-0.5",
          tone === "warning" && "bg-amber-500/15 text-amber-600",
          tone === "critical" && "bg-destructive/15 text-destructive",
        )}
      >
        →
      </span>
    </Link>
  );
}

// ─── Main Tab ─────────────────────────────────────────────────────────────────

export function AdminStatusTab() {
  const { data, dict } = useAdminPageContext();
  const queryClient = useQueryClient();
  const [isRefreshing, setIsRefreshing] = useState(false);

  const ops = data.operationsSummary;
  const unhealthy = ops.unhealthy_connectors;
  const missingCreds = data.connectors.filter((c) => !c.has_credentials && c.status === "active").length;
  const hasAttention =
    unhealthy > 0 ||
    missingCreds > 0 ||
    ops.connectors_with_consecutive_failures > 0 ||
    ops.connectors_with_backlog > 0;

  async function handleRefresh() {
    setIsRefreshing(true);
    try {
      await queryClient.invalidateQueries({ queryKey: adminDashboardQueryKey });
    } finally {
      setIsRefreshing(false);
    }
  }

  // Last refreshed from query cache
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

  const apiStatus = data.authDenied ? "forbidden" : data.apiOnline ? "online" : "offline";

  const queuedTone: MetricTone = data.queuedJobs === 0 ? "neutral" : data.queuedJobs <= 5 ? "warning" : "critical";
  const unhealthyTone: MetricTone = unhealthy === 0 ? "good" : unhealthy <= 2 ? "warning" : "critical";
  const drainsTone: MetricTone = ops.recent_warning_drains === 0 ? "good" : ops.recent_warning_drains <= 3 ? "warning" : "critical";

  return (
    <div className="space-y-4">
      {/* Combined status + hero card */}
      <div className="app-shell-card overflow-hidden">

        {/* Status bar row */}
        <div
          className={cn(
            "flex items-center gap-3 border-b px-5 py-2.5 text-sm",
            apiStatus === "forbidden" && "border-amber-500/30 bg-amber-500/5 text-amber-600",
            apiStatus === "online" && "border-border/50 text-foreground",
            apiStatus === "offline" && "border-destructive/30 bg-destructive/5 text-destructive",
          )}
        >
          {apiStatus === "offline" ? (
            <WifiOff className="h-4 w-4 shrink-0" />
          ) : (
            <StatusDot status={apiStatus} />
          )}
          <span className="font-medium">
            {data.authDenied
              ? dict.connectorsPage.apiForbidden
              : data.apiOnline
                ? dict.connectorsPage.apiConnected
                : dict.connectorsPage.apiFallback}
          </span>
          <span className="font-mono text-xs opacity-50">{data.apiBaseUrl}</span>
          <div className="ml-auto flex items-center gap-3">
            {lastRefreshedAt ? (
              <span className="text-xs opacity-60">{dict.connectorsPage.status.updatedAt.replace("{time}", lastRefreshedAt)}</span>
            ) : null}
            <button
              type="button"
              onClick={() => void handleRefresh()}
              disabled={isRefreshing}
              className="flex items-center gap-1.5 rounded-lg border border-current/15 px-2.5 py-1 text-xs font-medium opacity-70 transition-opacity hover:opacity-100 disabled:opacity-30"
            >
              <RefreshCw className={cn("h-3.5 w-3.5", isRefreshing && "animate-spin")} />
              {dict.connectorsPage.status.refresh}
            </button>
          </div>
        </div>

        {/* Health ring + content */}
        <div className="flex flex-col sm:flex-row">
          {/* Left panel: health ring */}
          <div className="flex flex-col items-center justify-center gap-3 border-b border-border/50 bg-linear-to-b from-muted/40 to-transparent px-8 py-8 sm:border-b-0 sm:border-r sm:bg-linear-to-r sm:py-10">
            <HealthRing
              healthy={ops.healthy_connectors}
              total={ops.total_connectors}
            />
            <p className="text-center text-xs font-medium text-muted-foreground">
              {dict.connectorsPage.status.healthyConnectors}
            </p>
          </div>

          {/* Right panel: title + metrics */}
          <div className="flex min-w-0 flex-1 flex-col">
            <div className="p-6 sm:p-7">
              <p className="app-kicker">{dict.connectorsPage.badge}</p>
              <h1 className="mt-1.5 text-xl font-semibold tracking-tight sm:text-2xl">
                {dict.connectorsPage.title}
              </h1>
              <p className="mt-1.5 text-sm leading-6 text-muted-foreground">
                {dict.connectorsPage.tabDescriptions.status}
              </p>
            </div>

            {/* Metrics row — dividers only, no nested cards */}
            <div className="grid grid-cols-2 border-t border-border/50 sm:grid-cols-4">
              <MetricCell
                label={dict.connectorsPage.metrics.connectors}
                value={String(data.connectors.length)}
                tone="neutral"
                className="border-r border-border/50"
              />
              <MetricCell
                label={dict.connectorsPage.metrics.jobs}
                value={String(data.queuedJobs)}
                tone={queuedTone}
                className="sm:border-r sm:border-border/50"
              />
              <MetricCell
                label={dict.connectorsPage.operations.metrics.unhealthyConnectors}
                value={String(unhealthy)}
                tone={unhealthyTone}
                className="border-r border-t border-border/50 sm:border-t-0"
              />
              <MetricCell
                label={dict.connectorsPage.operations.metrics.warningDrains}
                value={String(ops.recent_warning_drains)}
                tone={drainsTone}
                className="border-t border-border/50 sm:border-t-0"
              />
            </div>
          </div>
        </div>
      </div>

      {/* Needs Attention / Healthy */}
      {hasAttention ? (
        <div className="space-y-2">
          <p className="app-kicker px-1">{dict.connectorsPage.status.needsAttentionHeader}</p>
          <div className="grid gap-2 sm:grid-cols-2">
            <AttentionItem
              count={unhealthy}
              label={unhealthy === 1 ? dict.connectorsPage.status.attention.unhealthyLabel : dict.connectorsPage.status.attention.unhealthyLabelPlural}
              description={dict.connectorsPage.status.attention.unhealthyDescription}
              to="/admin/connectors"
              tone="critical"
            />
            <AttentionItem
              count={missingCreds}
              label={missingCreds === 1 ? dict.connectorsPage.status.attention.missingCredentialLabel : dict.connectorsPage.status.attention.missingCredentialLabelPlural}
              description={dict.connectorsPage.status.attention.missingCredentialDescription}
              to="/admin/connectors"
              tone="critical"
            />
            <AttentionItem
              count={ops.connectors_with_consecutive_failures}
              label={
                ops.connectors_with_consecutive_failures === 1
                  ? dict.connectorsPage.status.attention.consecutiveFailureLabel
                  : dict.connectorsPage.status.attention.consecutiveFailureLabelPlural
              }
              description={dict.connectorsPage.status.attention.consecutiveFailureDescription}
              to="/admin/synchronization"
              tone="warning"
            />
            <AttentionItem
              count={ops.connectors_with_backlog}
              label={
                ops.connectors_with_backlog === 1
                  ? dict.connectorsPage.status.attention.syncBacklogLabel
                  : dict.connectorsPage.status.attention.syncBacklogLabelPlural
              }
              description={dict.connectorsPage.status.attention.syncBacklogDescription}
              to="/admin/synchronization"
              tone="warning"
            />
          </div>
        </div>
      ) : ops.total_connectors > 0 ? (
        <div className="flex items-center gap-3 rounded-xl border border-green-500/25 bg-green-500/5 px-4 py-3">
            <CheckCircle2 className="h-4 w-4 text-green-700" />
          <p className="text-sm font-medium text-foreground">
            {dict.connectorsPage.status.allHealthy}
          </p>
        </div>
      ) : null}
    </div>
  );
}