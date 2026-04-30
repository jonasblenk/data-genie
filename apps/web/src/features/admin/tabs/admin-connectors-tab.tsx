import { AlertTriangle, Plus, RefreshCw, XCircle } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { OverflowMenu, OverflowMenuItem, OverflowMenuSeparator } from "@/components/ui/overflow-menu";
import type { ConnectorRecord } from "@/lib/api";
import { cn } from "@/lib/utils";

import { getConnectorPlugin, getPluginExtraString, getPluginScopeCount } from "../connectors/plugin-capabilities";
import { useAdminPageContext } from "../admin-context";
import { formatSyncTimestamp } from "../utils/admin-jobs";

// ─── Types ────────────────────────────────────────────────────────────────────

type ConnectorFilter = "all" | "active" | "attention" | "inactive";

// ─── Health classification ────────────────────────────────────────────────────

type ConnectorHealth = "healthy" | "warning" | "critical";

const QUEUE_ONLY_ATTENTION_REASONS = new Set([
  "queued_without_worker",
  "aging_backlog",
  "stalled_backlog",
]);

function hasOnlyQueueAttention(connector: ConnectorRecord) {
  const reasons = connector.health.attention_reasons;
  return reasons.length > 0 && reasons.every((reason) => QUEUE_ONLY_ATTENTION_REASONS.has(reason));
}

export function getConnectorHealth(connector: ConnectorRecord): ConnectorHealth {
  if (!connector.has_credentials) return "critical";
  if (connector.status !== "active") return "critical";
  if (hasOnlyQueueAttention(connector)) return "healthy";
  if (!connector.health.is_healthy) return "critical";
  if (connector.health.consecutive_failure_count > 0) return "warning";
  if (connector.health.attention_reasons.length > 0) return "warning";
  return "healthy";
}

function matchesFilter(connector: ConnectorRecord, filter: ConnectorFilter): boolean {
  if (filter === "all") return true;
  if (filter === "active") return connector.status === "active" && getConnectorHealth(connector) === "healthy";
  if (filter === "attention") return getConnectorHealth(connector) !== "healthy";
  if (filter === "inactive") return connector.status !== "active";
  return true;
}

// ─── Overflow Menu ────────────────────────────────────────────────────────────

function ConnectorOverflowMenu({
  connector,
  adminAccessRequired,
  syncingConnectorId,
  onOpenConnector,
  onOpenEditConnector,
  onQueueSync,
}: {
  connector: ConnectorRecord;
  adminAccessRequired: boolean;
  syncingConnectorId: string | null;
  onOpenConnector: (id: string) => void;
  onOpenEditConnector: (id: string) => void;
  onQueueSync: (id: string, options?: { fullSync?: boolean }) => void;
}) {
  const { dict } = useAdminPageContext();
  return (
    <OverflowMenu ariaLabel={dict.connectorsPage.actions.viewDetails}>
      <OverflowMenuItem onClick={() => onOpenConnector(connector.id)}>
        {dict.connectorsPage.actions.viewDetails}
      </OverflowMenuItem>
      <OverflowMenuItem
        disabled={adminAccessRequired}
        onClick={() => onOpenEditConnector(connector.id)}
      >
        {dict.connectorsPage.actions.editSettings}
      </OverflowMenuItem>
      <OverflowMenuSeparator />
      <OverflowMenuItem
        disabled={adminAccessRequired || syncingConnectorId === connector.id}
        onClick={() => onQueueSync(connector.id)}
      >
        {dict.connectorsPage.actions.queueSync}
      </OverflowMenuItem>
      <OverflowMenuItem
        disabled={adminAccessRequired || syncingConnectorId === connector.id}
        onClick={() => onQueueSync(connector.id, { fullSync: true })}
      >
        {dict.connectorsPage.actions.fullSync}
      </OverflowMenuItem>
    </OverflowMenu>
  );
}

// ─── Connector Card ───────────────────────────────────────────────────────────

function ConnectorCard({
  connector,
  adminAccessRequired,
  syncingConnectorId,
  onOpenConnector,
  onOpenEditConnector,
  onQueueSync,
}: {
  connector: ConnectorRecord;
  adminAccessRequired: boolean;
  syncingConnectorId: string | null;
  onOpenConnector: (id: string) => void;
  onOpenEditConnector: (id: string) => void;
  onQueueSync: (id: string, options?: { fullSync?: boolean }) => void;
}) {
  const { dict, locale } = useAdminPageContext();
  const health = getConnectorHealth(connector);
  const isSyncing = syncingConnectorId === connector.id;
  const connectorPlugin = getConnectorPlugin(connector);
  const scopeCount = getPluginScopeCount(connector, connectorPlugin);
  const scopeLabel = getPluginExtraString(connectorPlugin, "scope_label");

  return (
    <div
      className={cn(
        "relative app-shell-card rounded-l-none transition-shadow hover:shadow-sm",
        "border-l-4",
        health === "healthy" && "border-l-green-600/40 dark:border-l-green-500/30",
        health === "warning" && "border-l-amber-500/60",
        health === "critical" && "border-l-destructive/60",
      )}
    >
      {/* Header */}
      <div className="flex items-start justify-between gap-3 px-4 pt-4">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="truncate text-sm font-semibold text-foreground">{connector.name}</h3>
            <Badge variant={connector.status === "active" ? "default" : "secondary"} className="shrink-0 text-xs">
              {dict.statuses[connector.status]}
            </Badge>
          </div>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {connector.plugin?.label ?? connector.plugin_id}
          </p>
        </div>
        <ConnectorOverflowMenu
          connector={connector}
          adminAccessRequired={adminAccessRequired}
          syncingConnectorId={syncingConnectorId}
          onOpenConnector={onOpenConnector}
          onOpenEditConnector={onOpenEditConnector}
          onQueueSync={onQueueSync}
        />
      </div>

      {/* Health indicator row */}
      {health !== "healthy" && (
        <div
          className={cn(
            "mx-4 mt-3 flex items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium",
            health === "warning" && "bg-muted text-amber-600",
            health === "critical" && "bg-muted text-destructive",
          )}
        >
          {health === "critical" ? (
            <XCircle className="h-3.5 w-3.5 shrink-0" />
          ) : (
            <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
          )}
          <span>
            {!connector.has_credentials
              ? dict.connectorsPage.tiles.credentialMissing
              : connector.health.consecutive_failure_count > 0
                ? dict.connectorsPage.operations.failureCountValue.replace("{count}", String(connector.health.consecutive_failure_count))
                : connector.health.backlog_job_count > 0
                  ? dict.connectorsPage.tiles.backlogJobsInBacklog.replace("{count}", String(connector.health.backlog_job_count))
                  : dict.connectorsPage.tiles.needsAttention}
          </span>
        </div>
      )}

      {/* Stats */}
      <div className={cn("grid gap-3 px-4 py-3", scopeLabel !== null ? "grid-cols-3" : "grid-cols-2")}>
        <div>
          <p className="text-[10px] font-medium uppercase tracking-widest text-muted-foreground">
            {dict.connectorsPage.tiles.latestSync}
          </p>
          <p className="mt-0.5 text-xs font-medium text-foreground">
            {formatSyncTimestamp(connector.latest_sync_job, locale, dict.connectorsPage.tiles.neverRun)}
          </p>
        </div>
        <div>
          <p className="text-[10px] font-medium uppercase tracking-widest text-muted-foreground">
            {dict.connectorsPage.tiles.backlogLabel}
          </p>
          <p className={cn(
            "mt-0.5 text-xs font-medium",
            connector.health.backlog_job_count > 0 ? "text-amber-600" : "text-foreground",
          )}>
            {dict.connectorsPage.tiles.backlogJobCount.replace("{count}", String(connector.health.backlog_job_count))}
          </p>
        </div>
        {scopeLabel !== null && (
          <div>
            <p className="text-[10px] font-medium uppercase tracking-widest text-muted-foreground">
              {scopeLabel}
            </p>
            <p className="mt-0.5 text-xs font-medium text-foreground">
              {scopeCount ?? "—"}
            </p>
          </div>
        )}
      </div>

      {/* Primary action */}
      <div className="border-t border-border/60 px-4 py-4">
        <Button
          type="button"
          variant="outline"
          className="w-full text-xs"
          disabled={adminAccessRequired || isSyncing}
          onClick={() => onQueueSync(connector.id)}
        >
          {isSyncing ? (
            <>
              <RefreshCw className="mr-1.5 h-3 w-3 animate-spin" />
              {dict.connectorsPage.tiles.syncing}
            </>
          ) : (
            <>
              <RefreshCw className="mr-1.5 h-3 w-3" />
              {dict.connectorsPage.actions.queueSync}
            </>
          )}
        </Button>
      </div>
    </div>
  );
}

// ─── Add Connector Tile ───────────────────────────────────────────────────────

function AddConnectorTile({
  disabled,
  onClick,
}: {
  disabled: boolean;
  onClick: () => void;
}) {
  const { dict } = useAdminPageContext();
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      className={cn(
        "flex min-h-48 flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed border-border/70 bg-background/40 text-muted-foreground transition-colors",
        !disabled && "cursor-pointer hover:border-primary/40 hover:bg-primary/5 hover:text-foreground",
        disabled && "cursor-not-allowed opacity-50",
      )}
    >
      <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-border/60 bg-background">
        <Plus className="h-5 w-5" />
      </div>
      <span className="text-sm font-medium">{dict.connectorsPage.actions.addConnector}</span>
    </button>
  );
}

// ─── Main Tab ─────────────────────────────────────────────────────────────────

export function AdminConnectorsTab({
  syncingConnectorId,
  onOpenCreateDialog,
  onOpenConnector,
  onOpenEditConnector,
  onQueueSync,
}: {
  syncingConnectorId: string | null;
  onOpenCreateDialog: () => void;
  onOpenConnector: (connectorId: string) => void;
  onOpenEditConnector: (connectorId: string) => void;
  onQueueSync: (connectorId: string, options?: { fullSync?: boolean }) => void;
}) {
  const { adminAccessRequired, data, dict } = useAdminPageContext();
  const [filter, setFilter] = useState<ConnectorFilter>("all");

  const filtered = data.connectors.filter((c) => matchesFilter(c, filter));
  const attentionCount = data.connectors.filter((c) => getConnectorHealth(c) !== "healthy").length;

  const filterOptions: { value: ConnectorFilter; label: string; count?: number }[] = [
    { value: "all", label: dict.connectorsPage.filterTabs.all, count: data.connectors.length },
    { value: "active", label: dict.connectorsPage.filterTabs.healthy },
    { value: "attention", label: dict.connectorsPage.filterTabs.attention, count: attentionCount },
    { value: "inactive", label: dict.connectorsPage.filterTabs.inactive },
  ];

  if (data.authDenied) {
    return (
      <div className="flex items-center gap-3 rounded-xl border border-amber-500/30 bg-amber-500/8 px-4 py-3 text-sm text-amber-700 dark:text-amber-400">
        <AlertTriangle className="h-4 w-4 shrink-0" />
        <span>{dict.connectorsPage.accessDeniedBody}</span>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-1 rounded-xl p-1">
          {filterOptions.map((opt) => (
            <button
              key={opt.value}
              type="button"
              onClick={() => setFilter(opt.value)}
              className={cn(
                "flex items-center gap-1.5 rounded-lg border border-transparent px-3 py-1.5 text-sm font-medium transition-colors",
                filter === opt.value
                  ? "border-primary/20 bg-primary/12 text-primary"
                  : "text-muted-foreground hover:bg-secondary/80 hover:text-foreground",
              )}
            >
              {opt.label}
              {opt.count !== undefined && (
                <span
                  className={cn(
                    "rounded-full px-1.5 py-0.5 text-[11px] font-semibold tabular-nums",
                    filter === opt.value ? "bg-primary/15 text-primary" : "bg-muted text-muted-foreground",
                    opt.value === "attention" && opt.count > 0 && filter !== opt.value && "bg-red-500/10 text-red-600 dark:bg-red-500/8 dark:text-red-400/70",
                  )}
                >
                  {opt.count}
                </span>
              )}
            </button>
          ))}
        </div>
      </div>

      {/* Grid */}
      {filtered.length === 0 && filter === "all" ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          <AddConnectorTile disabled={adminAccessRequired} onClick={onOpenCreateDialog} />
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {filtered.map((connector) => (
            <ConnectorCard
              key={connector.id}
              connector={connector}
              adminAccessRequired={adminAccessRequired}
              syncingConnectorId={syncingConnectorId}
              onOpenConnector={onOpenConnector}
              onOpenEditConnector={onOpenEditConnector}
              onQueueSync={onQueueSync}
            />
          ))}
          {filter === "all" && (
            <AddConnectorTile disabled={adminAccessRequired} onClick={onOpenCreateDialog} />
          )}
          {filtered.length === 0 && filter !== "all" && (
            <div className="col-span-full rounded-xl border border-dashed border-border/60 p-8 text-center text-sm text-muted-foreground">
              {dict.connectorsPage.filterTabs.emptyCategory}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
