import { CheckCircle2, ChevronRight, Clock3, LockKeyhole, RefreshCcw } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DialogShell } from "@/components/ui/dialog";
import type { ConnectorRecord } from "@/lib/api";
import { useAdminPageContext } from "../admin-context";
import { DataCell, DataTable, EmptyStateCard, StatusTile } from "../admin-ui";
import { getPluginExtraString } from "../connectors/plugin-i18n";
import { formatCredentialAuthKindLabel } from "../connectors/connector-form";
import {
  formatDateTime,
  formatSourceCursorSummary,
  getDisplayedJobMetric,
  getJobBadgeVariant,
  getJobTimestampValue,
  isStoppableJob,
  isStoppingJob,
} from "../utils/admin-jobs";
import { PluginOauthCard } from "./connector-dialog-sections";

const DEFAULT_PLUGIN_AUTH_CARD_TITLE = "Connector authorization";
const DEFAULT_PLUGIN_AUTH_CARD_BODY =
  "Use the plugin authorization flow to connect this workspace-owned integration.";
const DEFAULT_PLUGIN_AUTH_BUSY_LABEL = "Connecting...";
const DEFAULT_PLUGIN_AUTH_ERROR_TITLE = "Connector authorization failed";
const DEFAULT_PLUGIN_AUTH_CONNECT_LABEL = "Connect";
const DEFAULT_PLUGIN_AUTH_RECONNECT_LABEL = "Reconnect";

function SectionPanel({ title, action, children }: { title: string; action?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3">
        <h3 className="shrink-0 text-xs font-semibold text-foreground">{title}</h3>
        <div className="h-px flex-1 bg-border/40" />
        {action}
      </div>
      {children}
    </div>
  );
}

function MetricChip({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-col gap-1 rounded-lg border border-border/50 bg-background/40 px-3 py-2.5">
      <span className="app-kicker">{label}</span>
      <span className="text-lg font-semibold tabular-nums text-foreground">{value}</span>
    </div>
  );
}

function SyncTimeline({
  label,
  value,
  tone,
}: {
  label: string;
  value: string;
  tone: "success" | "failure" | "neutral";
}) {
  return (
    <div className="flex items-center justify-between gap-4 rounded-lg border border-border/50 bg-background/40 px-3 py-2.5">
      <span className="app-kicker">{label}</span>
      <span
        className={
          tone === "success"
            ? "text-sm font-medium text-green-700 dark:text-green-700"
            : tone === "failure"
              ? "text-sm font-medium text-red-500 dark:text-red-400"
              : "text-sm font-medium text-muted-foreground"
        }
      >
        {value}
      </span>
    </div>
  );
}

export function AdminConnectorDetailsDialog({
  open,
  onClose,
  cancellingJobId,
  connector,
  connectingConnectorId,
  oauthErrorMessage,
  onCancelSync,
  onConnectPlugin,
}: {
  open: boolean;
  onClose: () => void;
  cancellingJobId: string | null;
  connector: ConnectorRecord | null;
  connectingConnectorId: string | null;
  oauthErrorMessage: string | null;
  onCancelSync: (connectorId: string, jobId: string) => Promise<void>;
  onConnectPlugin: (connectorId: string) => Promise<void>;
}) {
  const { dict, locale } = useAdminPageContext();
  const activeJob = connector?.recent_sync_jobs.find((job) =>
    job.display_status === "queued"
    || job.display_status === "running"
    || job.display_status === "stale"
    || job.display_status === "stopping",
  ) ?? null;
  const oauthTitle =
    getPluginExtraString(connector?.plugin, ["admin", "auth", "card_title"]) ??
    DEFAULT_PLUGIN_AUTH_CARD_TITLE;
  const oauthBody =
    getPluginExtraString(connector?.plugin, ["admin", "auth", "card_body"]) ??
    DEFAULT_PLUGIN_AUTH_CARD_BODY;
  const oauthBusyLabel =
    getPluginExtraString(connector?.plugin, ["admin", "auth", "connect_busy_label"]) ??
    DEFAULT_PLUGIN_AUTH_BUSY_LABEL;
  const oauthErrorTitle =
    getPluginExtraString(connector?.plugin, ["admin", "auth", "start_error_title"]) ??
    DEFAULT_PLUGIN_AUTH_ERROR_TITLE;
  const stopButtonLabel = activeJob && (isStoppingJob(activeJob) || cancellingJobId === activeJob.id)
    ? dict.connectorsPage.history.stopping
    : dict.connectorsPage.history.stop;

  return (
    <DialogShell
      open={open}
      onClose={onClose}
      title={connector?.name ?? dict.connectorsPage.liveTitle}
      description={
        connector
          ? (connector.plugin?.label ?? connector.plugin_id)
          : dict.connectorsPage.liveDescription
      }
      wide
    >
      {connector ? (
        <div className="grid gap-6 xl:grid-cols-[minmax(0,1.1fr)_22rem]">
          {/* ── Left column ─────────────────────────────────── */}
          <div className="space-y-6">

            {/* Status tiles */}
            <div className="grid gap-2.5 sm:grid-cols-2 xl:grid-cols-4">
              <StatusTile
                icon={CheckCircle2}
                label={dict.connectorsPage.tiles.health}
                value={
                  connector.health.is_healthy
                    ? dict.connectorsPage.tiles.healthy
                    : dict.connectorsPage.tiles.attention
                }
              />
              <StatusTile
                icon={LockKeyhole}
                label={dict.connectorsPage.tiles.credentials}
                value={
                  connector.has_credentials
                    ? dict.connectorsPage.tiles.credentialPresent
                    : dict.connectorsPage.tiles.credentialMissing
                }
              />
              <StatusTile
                icon={RefreshCcw}
                label={dict.connectorsPage.tiles.latestSync}
                value={
                  connector.latest_sync_job
                    ? dict.statuses[connector.latest_sync_job.status]
                    : dict.connectorsPage.tiles.neverRun
                }
              />
              <StatusTile
                icon={Clock3}
                label={dict.connectorsPage.tiles.updated}
                value={formatDateTime(connector.updated_at, locale)}
              />
            </div>

            {/* Recent sync jobs — most actionable first */}
            <SectionPanel
              title={dict.connectorsPage.history.title}
              action={
                activeJob ? (
                  <Button
                    type="button"
                    variant="outline"
                    className="h-8 px-3 text-xs"
                    disabled={cancellingJobId === activeJob.id || isStoppingJob(activeJob) || !isStoppableJob(activeJob)}
                    onClick={() => void onCancelSync(connector.id, activeJob.id)}
                  >
                    {stopButtonLabel}
                  </Button>
                ) : null
              }
            >
              {connector.recent_sync_jobs.length === 0 ? (
                <EmptyStateCard body={dict.connectorsPage.history.empty} compact />
              ) : (
                <DataTable
                  headers={[
                    dict.connectorsPage.tables.jobs.status,
                    dict.connectorsPage.tables.jobs.updated,
                    dict.connectorsPage.tables.jobs.documents,
                    dict.connectorsPage.tables.jobs.chunks,
                  ]}
                >
                  {connector.recent_sync_jobs.map((job) => (
                    <tr key={job.id} className="border-t border-border/60 align-middle">
                      <DataCell>
                        <Badge variant={getJobBadgeVariant(job.display_status)}>
                          {dict.statuses[job.display_status]}
                        </Badge>
                      </DataCell>
                      <DataCell>
                        {formatDateTime(getJobTimestampValue(job), locale)}
                      </DataCell>
                      <DataCell>{getDisplayedJobMetric(job, "document_count")}</DataCell>
                      <DataCell>{getDisplayedJobMetric(job, "chunk_count")}</DataCell>
                    </tr>
                  ))}
                </DataTable>
              )}
            </SectionPanel>

            {/* Queue counters */}
            <SectionPanel title={dict.connectorsPage.healthMeta.title}>
              <div className="grid grid-cols-3 gap-2.5 sm:grid-cols-4">
                <MetricChip
                  label={dict.connectorsPage.healthMeta.queueDepth}
                  value={String(connector.health.backlog_job_count)}
                />
                <MetricChip
                  label={dict.connectorsPage.healthMeta.queuedJobs}
                  value={String(connector.health.queued_job_count)}
                />
                <MetricChip
                  label={dict.connectorsPage.healthMeta.runningJobs}
                  value={String(connector.health.running_job_count)}
                />
                <MetricChip
                  label={dict.connectorsPage.healthMeta.consecutiveFailures}
                  value={String(connector.health.consecutive_failure_count)}
                />
              </div>
              <div className="space-y-1.5">
                <SyncTimeline
                  label={dict.connectorsPage.healthMeta.lastSuccess}
                  value={
                    connector.health.last_success_at
                      ? formatDateTime(connector.health.last_success_at, locale)
                      : dict.connectorsPage.healthMeta.neverSucceeded
                  }
                  tone={connector.health.last_success_at ? "success" : "neutral"}
                />
                <SyncTimeline
                  label={dict.connectorsPage.healthMeta.lastFailure}
                  value={
                    connector.health.last_failure_at
                      ? formatDateTime(connector.health.last_failure_at, locale)
                      : dict.connectorsPage.healthMeta.neverFailed
                  }
                  tone={connector.health.last_failure_at ? "failure" : "neutral"}
                />
              </div>

              {/* Collapsible cursor/technical details */}
              <details className="group">
                <summary className="flex cursor-pointer list-none items-center gap-1.5 text-xs font-medium text-muted-foreground hover:text-foreground">
                  <ChevronRight className="size-3.5 transition-transform group-open:rotate-90" />
                  {dict.connectorsPage.healthMeta.cursorStrategy || "Technical details"}
                </summary>
                <div className="mt-3 space-y-1.5">
                  {connector.health.sync_state_cursor_token ? (
                    <div className="rounded-lg border border-border/50 bg-background/40 px-3 py-2.5">
                      <p className="app-kicker mb-1">{dict.connectorsPage.healthMeta.cursor}</p>
                      <p className="break-all font-mono text-[11px] text-foreground">
                        {connector.health.sync_state_cursor_token}
                      </p>
                    </div>
                  ) : null}
                  {connector.health.sync_state_source_cursor ? (
                    <div className="rounded-lg border border-border/50 bg-background/40 px-3 py-2.5">
                      <p className="app-kicker mb-1">{dict.connectorsPage.healthMeta.sourceCursor}</p>
                      <p className="break-all font-mono text-[11px] text-foreground">
                        {formatSourceCursorSummary(connector.health.sync_state_source_cursor) ??
                          JSON.stringify(connector.health.sync_state_source_cursor)}
                      </p>
                    </div>
                  ) : null}
                  {connector.health.oldest_backlog_job_at ? (
                    <div className="flex items-center justify-between gap-4 rounded-lg border border-border/50 bg-background/40 px-3 py-2.5">
                      <span className="app-kicker">{dict.connectorsPage.healthMeta.oldestBacklog}</span>
                      <span className="text-sm font-medium text-muted-foreground">
                        {formatDateTime(connector.health.oldest_backlog_job_at, locale)}
                      </span>
                    </div>
                  ) : null}
                  {connector.health.latest_cursor_strategy ? (
                    <div className="flex items-center justify-between gap-4 rounded-lg border border-border/50 bg-background/40 px-3 py-2.5">
                      <span className="app-kicker">{dict.connectorsPage.healthMeta.cursorStrategy}</span>
                      <span className="font-mono text-xs text-foreground">
                        {connector.health.latest_cursor_strategy}
                      </span>
                    </div>
                  ) : null}
                </div>
              </details>
            </SectionPanel>
          </div>

          {/* ── Right column ────────────────────────────────── */}
          <div className="space-y-6">

            {/* Credentials */}
            <SectionPanel title={dict.connectorsPage.credentialMeta.title}>
              {connector.credential ? (
                <div className="overflow-hidden rounded-xl border border-border/50">
                  {[
                    [
                      dict.connectorsPage.credentialMeta.authKind,
                      formatCredentialAuthKindLabel(connector.credential.auth_kind, dict),
                    ],
                    [
                      dict.connectorsPage.credentialMeta.credentialValue,
                      connector.credential.auth_kind === "oauth_refresh_token"
                        ? dict.connectorsPage.credentialMeta.oauthManaged
                        : connector.credential.env_ref ?? (
                            connector.credential.has_value
                              ? dict.connectorsPage.credentialMeta.storedInDatabase
                              : "—"
                          ),
                    ],
                    [
                      dict.connectorsPage.credentialMeta.addedAt,
                      formatDateTime(connector.credential.created_at, locale),
                    ],
                    [
                      dict.connectorsPage.credentialMeta.rotatedAt,
                      connector.credential.rotated_at
                        ? formatDateTime(connector.credential.rotated_at, locale)
                        : dict.connectorsPage.credentialMeta.neverRotated,
                    ],
                  ].map(([label, value], i) => (
                    <div
                      key={label}
                      className={`grid grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)] gap-3 px-3.5 py-2.5 ${i > 0 ? "border-t border-border/35" : ""} ${i % 2 === 0 ? "bg-background/50" : "bg-background/25"}`}
                    >
                      <span className="app-kicker flex items-center">{label}</span>
                      <span className="break-all text-right font-mono text-[11px] text-foreground">
                        {value}
                      </span>
                    </div>
                  ))}
                </div>
              ) : (
                <EmptyStateCard body={dict.connectorsPage.credentialMeta.empty} compact />
              )}
            </SectionPanel>

            {/* Plugin OAuth */}
            {connector.plugin?.auth.kind === "oauth" ? (
              <PluginOauthCard
                title={oauthTitle}
                body={oauthBody}
                buttonLabel={
                  connectingConnectorId === connector.id
                    ? oauthBusyLabel
                    : connector.credential?.auth_kind === "oauth_refresh_token"
                      ? (connector.plugin?.auth.reconnect_label ?? DEFAULT_PLUGIN_AUTH_RECONNECT_LABEL)
                      : (connector.plugin?.auth.connect_label ?? DEFAULT_PLUGIN_AUTH_CONNECT_LABEL)
                }
                disabled={connectingConnectorId === connector.id}
                oauthErrorMessage={oauthErrorMessage}
                oauthErrorTitle={oauthErrorTitle}
                onConnect={() => void onConnectPlugin(connector.id)}
              />
            ) : null}

            {/* Configuration JSON */}
            <SectionPanel title={dict.connectorsPage.tables.connector.config}>
              <pre className="max-h-52 overflow-y-auto overflow-x-hidden rounded-xl border border-border/50 bg-background/60 p-4 text-[11px] leading-relaxed text-foreground">
                {JSON.stringify(connector.config_json, null, 2)}
              </pre>
            </SectionPanel>
          </div>
        </div>
      ) : null}
    </DialogShell>
  );
}
