import { CheckCircle2, Loader2, XCircle, AlertTriangle, RefreshCw } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  disconnectUserPluginAuth,
  listAllUserPluginConnections,
  startUserPluginAuth,
  type UserPluginConnectionRecord,
} from "@/lib/api";
import type { Dictionary } from "@/lib/i18n";
import { cn } from "@/lib/utils";

const userPluginConnectionsQueryKey = ["user-plugin-connections"] as const;

type AuthStatus = "connected" | "reconnect_required" | "revoked" | "missing";

function getAuthStatus(connection: UserPluginConnectionRecord): AuthStatus {
  if (connection.user_auth_ready) return "connected";
  const s = connection.user_auth_status as AuthStatus;
  if (s === "reconnect_required" || s === "revoked") return s;
  return "missing";
}

function PluginConnectionCard({
  connection,
  isPendingDisconnect,
  onConnect,
  onDisconnect,
  dict,
}: {
  connection: UserPluginConnectionRecord;
  isPendingDisconnect: boolean;
  onConnect: (connection: UserPluginConnectionRecord) => void;
  onDisconnect: () => void;
  dict: Dictionary;
}) {
  const s = dict.settings.integrations;
  const status = getAuthStatus(connection);
  const isReady = connection.workspace_connector_ready;

  return (
    <div
      className={cn(
        "app-shell-card rounded-l-none border-l-4 transition-shadow hover:shadow-sm",
        status === "connected" && "border-l-green-600/40 dark:border-l-green-500/30",
        status === "reconnect_required" && "border-l-amber-500/60",
        status === "revoked" && "border-l-destructive/60",
        status === "missing" && "border-l-border",
      )}
    >
      {/* Header */}
      <div className="flex items-start justify-between gap-3 px-4 pt-4">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="truncate text-sm font-semibold text-foreground">
              {connection.connector_name}
            </h3>
            <Badge
              variant={status === "connected" ? "default" : "secondary"}
              className="shrink-0 text-xs"
            >
              {status === "connected"
                ? s.userConnected
                : status === "reconnect_required"
                  ? s.reconnectRequired
                  : status === "revoked"
                    ? s.revoked
                    : s.notConnected}
            </Badge>
          </div>
          <p className="mt-0.5 text-xs text-muted-foreground">{connection.plugin_label}</p>
        </div>

        <div className="shrink-0">
          {status === "connected" ? (
            <CheckCircle2 className="h-4 w-4 text-green-700 dark:text-green-700" />
          ) : status === "reconnect_required" || status === "revoked" ? (
            <AlertTriangle className="h-4 w-4 text-amber-500" />
          ) : (
            <XCircle className="h-4 w-4 text-muted-foreground/50" />
          )}
        </div>
      </div>

      {/* Status message for non-healthy states */}
      {(status === "reconnect_required" || status === "revoked") && (
        <div className="mx-4 mt-3 flex items-center gap-2 rounded-lg bg-muted px-3 py-2 text-xs font-medium text-amber-600 dark:text-amber-500">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
          <span>
            {status === "reconnect_required"
              ? s.reconnectRequiredMessage
              : s.revokedMessage}
          </span>
        </div>
      )}

      {/* Stats row */}
      <div className="px-4 py-3">
        <p className="text-[10px] font-medium uppercase tracking-widest text-muted-foreground">
          Account
        </p>
        <p className="mt-0.5 truncate text-xs font-medium text-foreground">
          {connection.external_account_email ?? connection.external_account_display_name ?? "—"}
        </p>
      </div>

      {/* Action footer */}
      <div className="border-t border-border/60 px-4 py-3">
        {!isReady ? (
          <Button type="button" variant="outline" className="w-full text-xs" disabled>
            {s.workspaceNotReadyButton}
          </Button>
        ) : status === "connected" ? (
          <div className="flex gap-2">
            <Button
              type="button"
              variant="outline"
              className="flex-1 text-xs"
              onClick={() => onConnect(connection)}
            >
              <RefreshCw className="mr-1.5 h-3 w-3" />
              {s.reconnectPlugin.replace("{plugin}", connection.plugin_label)}
            </Button>
            <Button
              type="button"
              variant="outline"
              className="flex-1 text-xs"
              disabled={isPendingDisconnect}
              onClick={onDisconnect}
            >
              {isPendingDisconnect ? (
                <Loader2 className="mr-1.5 h-3 w-3 animate-spin" />
              ) : null}
              {s.disconnect}
            </Button>
          </div>
        ) : (
          <Button
            type="button"
            className="w-full text-xs"
            onClick={() => onConnect(connection)}
          >
            {status === "reconnect_required" || status === "revoked"
              ? s.reconnectPlugin.replace("{plugin}", connection.plugin_label)
              : s.connectPlugin.replace("{plugin}", connection.plugin_label)}
          </Button>
        )}
      </div>
    </div>
  );
}

export function SettingsIntegrationsTab({ dict }: { dict: Dictionary }) {
  const s = dict.settings.integrations;
  const queryClient = useQueryClient();
  const { data = [], isLoading, error } = useQuery({
    queryKey: userPluginConnectionsQueryKey,
    queryFn: listAllUserPluginConnections,
  });

  const disconnectMutation = useMutation({
    mutationFn: async (connection: UserPluginConnectionRecord) => disconnectUserPluginAuth(connection.plugin_id, connection.connector_id),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: userPluginConnectionsQueryKey });
      await queryClient.invalidateQueries({ queryKey: ["approval-connectors"] });
    },
  });

  async function handleConnect(connection: UserPluginConnectionRecord) {
    if (typeof window === "undefined") return;
    const redirectUri = `${window.location.origin}/auth/callback?pluginId=${encodeURIComponent(connection.plugin_id)}&connectorId=${encodeURIComponent(connection.connector_id)}&authMode=user`;
    window.sessionStorage.setItem(
      "user-plugin-auth-context",
      JSON.stringify({
        returnPath: "/settings/integrations",
        connectorId: connection.connector_id,
        pluginId: connection.plugin_id,
        pluginLabel: connection.plugin_label,
      }),
    );
    const response = await startUserPluginAuth(connection.plugin_id, connection.connector_id, redirectUri);
    window.location.assign(response.authorization_url);
  }

  if (isLoading) {
    return (
      <div className="flex items-center gap-2 text-sm text-muted-foreground py-4">
        <Loader2 className="h-4 w-4 animate-spin" />
        {s.loadingConnections}
      </div>
    );
  }

  if (error instanceof Error) {
    return (
      <div className="flex items-center gap-3 rounded-xl border border-destructive/30 bg-destructive/8 px-4 py-3 text-sm text-destructive">
        <XCircle className="h-4 w-4 shrink-0" />
        {error.message}
      </div>
    );
  }

  if (data.length === 0) {
    return (
      <div className="app-shell-card flex flex-col items-center justify-center gap-3 px-6 py-12 text-center">
        <XCircle className="h-8 w-8 text-muted-foreground/40" />
        <div>
          <p className="text-sm font-medium text-foreground">{s.emptyTitle}</p>
          <p className="mt-1 text-sm text-muted-foreground">{s.emptyDescription}</p>
        </div>
      </div>
    );
  }

  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
      {data.map((connection) => (
        <PluginConnectionCard
          key={connection.connector_id}
          connection={connection}
          isPendingDisconnect={
            disconnectMutation.isPending &&
            disconnectMutation.variables?.connector_id === connection.connector_id &&
            disconnectMutation.variables?.plugin_id === connection.plugin_id
          }
          onConnect={(c) => void handleConnect(c)}
          onDisconnect={() => void disconnectMutation.mutateAsync(connection)}
          dict={dict}
        />
      ))}
    </div>
  );
}
