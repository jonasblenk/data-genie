import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import {
  disconnectUserPluginAuth,
  listAllUserPluginConnections,
  startUserPluginAuth,
  type UserPluginConnectionRecord,
} from "@/lib/api";

const userPluginConnectionsQueryKey = ["user-plugin-connections"] as const;

export function SettingsIntegrationsPage() {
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
    if (typeof window === "undefined") {
      return;
    }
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

  return (
    <main className="mx-auto w-full max-w-5xl px-4 py-8 sm:px-6 lg:px-8">
      <section className="app-shell-card p-6 sm:p-8">
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Settings</h1>
        <p className="mt-3 text-sm leading-7 text-muted-foreground">
          Connect your accounts per workspace connector for approval-backed plugin write actions.
        </p>
      </section>

      <section className="mt-6 space-y-4">
        {isLoading ? <p className="text-sm text-muted-foreground">Loading integrations...</p> : null}
        {error instanceof Error ? <p className="text-sm text-destructive">{error.message}</p> : null}
        {data.map((connection) => {
          const needsReconnect =
            connection.user_auth_status === "reconnect_required" || connection.user_auth_status === "revoked";
          return (
            <article key={connection.connector_id} className="app-shell-card p-6">
              <div className="flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
                <div className="space-y-2">
                  <h2 className="text-lg font-semibold">{connection.connector_name}</h2>
                  <p className="text-sm text-muted-foreground">
                    Workspace status: {connection.workspace_connector_ready ? "ready" : "not ready"}
                  </p>
                  <p className="text-sm text-muted-foreground">
                    User status: {connection.user_auth_ready ? "connected" : connection.user_auth_status}
                  </p>
                  {connection.external_account_display_name ? (
                    <p className="text-sm text-foreground">
                      Connected as {connection.external_account_display_name}
                      {connection.external_account_email ? ` (${connection.external_account_email})` : ""}
                    </p>
                  ) : null}
                  {connection.last_verified_at ? (
                    <p className="text-sm text-muted-foreground">Last verified: {connection.last_verified_at}</p>
                  ) : null}
                </div>
                <div className="flex flex-wrap gap-2">
                  {!connection.workspace_connector_ready ? (
                    <Button type="button" disabled>
                      Workspace connector not ready
                    </Button>
                  ) : null}
                  {connection.workspace_connector_ready && !connection.user_auth_ready ? (
                    <Button type="button" onClick={() => void handleConnect(connection)}>
                      {needsReconnect ? `Reconnect ${connection.plugin_label}` : `Connect ${connection.plugin_label}`}
                    </Button>
                  ) : null}
                  {connection.user_auth_ready ? (
                    <>
                      <Button type="button" variant="outline" onClick={() => void handleConnect(connection)}>
                        {`Reconnect ${connection.plugin_label}`}
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        disabled={disconnectMutation.isPending}
                        onClick={() => void disconnectMutation.mutateAsync(connection)}
                      >
                        Disconnect
                      </Button>
                    </>
                  ) : null}
                </div>
              </div>
            </article>
          );
        })}
      </section>
    </main>
  );
}
