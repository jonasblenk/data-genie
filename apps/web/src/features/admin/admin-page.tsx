import type { ConnectorRecord } from "@/lib/api";
import type { Locale } from "@/lib/i18n";
import { useEffect } from "react";

import { showToast } from "@/components/toast";

import { Button } from "@/components/ui/button";
import { getAdminNavigationItems } from "./admin-navigation";
import { AdminPageProvider } from "./admin-context";
import { AdminConnectorDetailsDialog } from "./dialogs/admin-connector-details-dialog";
import { AdminCreateConnectorDialog } from "./dialogs/admin-create-connector-dialog";
import { AdminCreateUserDialog, AdminDeleteUserDialog } from "./dialogs/admin-user-dialogs";
import { AdminEditConnectorDialog } from "./dialogs/admin-edit-connector-dialog";
import { TabButton, getAdminTabHref } from "./admin-ui";
import { useAdminPageModel } from "./hooks/use-admin-page-model";
import { AdminEmbeddingsTab } from "./tabs/admin-embeddings-tab";
import { AdminConnectorsTab, getConnectorHealth } from "./tabs/admin-connectors-tab";
import { AdminDocumentsTab } from "./tabs/admin-documents-tab";
import { AdminProvidersTab } from "./tabs/admin-providers-tab";
import { AdminStatusTab } from "./tabs/admin-status-tab";
import { AdminSyncTab } from "./tabs/admin-sync-tab";
import { AdminUsersTab } from "./tabs/admin-users-tab";
import type { AdminTabId } from "./types";

export type { AdminTabId } from "./types";

export function AdminPage({
  locale,
  activeTab,
}: {
  locale: Locale;
  activeTab: AdminTabId;
}) {
  const {
    actions,
    adminPageContextValue,
    pluginOptions,
    dict,
    editingConnector,
    flash,
    recentJobRows,
    selectedPlugin,
    selectedConnector,
    state,
  } = useAdminPageModel(locale);
  const adminNavigationItems = getAdminNavigationItems(dict);

  useEffect(() => {
    if (flash) showToast(flash);
  }, [flash]);

  // Per-tab indicator dot computation
  const ops = adminPageContextValue.data.operationsSummary;
  const connectors = adminPageContextValue.data.connectors;
  const tabDots: Partial<Record<AdminTabId, "warning" | "error">> = {};

  const unhealthyConnectors = connectors.filter((connector) => getConnectorHealth(connector) !== "healthy").length;
  const missingCreds = connectors.filter((c) => !c.has_credentials && c.status === "active").length;
  if (unhealthyConnectors > 0 || missingCreds > 0) {
    tabDots.connectors = "error";
  }
  if (ops.connectors_with_consecutive_failures > 0 || ops.recent_failed_drains > 0) {
    tabDots.synchronization = "error";
  } else if (ops.connectors_with_backlog > 0 || ops.recent_warning_drains > 0) {
    tabDots.synchronization = "warning";
  }

  return (
    <AdminPageProvider value={adminPageContextValue}>
      <div className="flex h-full flex-col">
        {/* Full-width tab bar — shrink-0, never scrolls */}
        <div className="shrink-0">
          <div className="mx-auto w-full max-w-384 px-4 sm:px-6 lg:px-8">
            <div className="flex items-end">
              <div className="min-w-0 flex-1">
                <div className="app-tab-list">
                  {adminNavigationItems.map((item) => (
                    <TabButton
                      key={item.id}
                      active={activeTab === item.id}
                      icon={item.icon}
                      label={item.label}
                      to={getAdminTabHref(item.id)}
                      dot={tabDots[item.id]}
                    />
                  ))}
                </div>
              </div>
              {activeTab === "providers" ? (
                <div className="shrink-0 pb-2">
                  <Button
                    type="submit"
                    form="admin-providers-form"
                    disabled={adminPageContextValue.adminAccessRequired || state.isSavingProviderRegistry}
                  >
                    Save settings
                  </Button>
                </div>
              ) : activeTab === "embeddings" ? (
                <div className="shrink-0 pb-2">
                  <Button
                    type="submit"
                    form="admin-embeddings-form"
                    disabled={adminPageContextValue.adminAccessRequired || state.isSavingEmbedding}
                  >
                    {dict.connectorsPage.aiAdmin.saveEmbeddings}
                  </Button>
                </div>
              ) : null}
            </div>
          </div>
        </div>

        {/* Scrollable content — the only place with a scrollbar (documents tab manages its own) */}
        <div className={activeTab === "documents" ? "flex min-h-0 flex-1 flex-col overflow-x-auto overflow-y-hidden" : "min-h-0 flex-1 overflow-y-auto overflow-x-hidden"}>
          <main className={activeTab === "documents" ? "mx-auto flex min-h-0 min-w-310 w-full max-w-384 flex-1 flex-col px-4 py-4 sm:px-6 lg:px-8" : "mx-auto w-full max-w-384 px-4 py-4 sm:px-6 lg:px-8"}>
            {activeTab === "documents" ? <AdminDocumentsTab /> : (
            <div className="space-y-4">
              {activeTab === "status" ? <AdminStatusTab /> : null}

              {activeTab === "connectors" ? (
                <AdminConnectorsTab
                  syncingConnectorId={state.syncingConnectorId}
                  onOpenCreateDialog={() => actions.setIsCreateDialogOpen(true)}
                  onOpenConnector={(connectorId) => actions.setSelectedConnectorId(connectorId)}
                  onOpenEditConnector={(connectorId) => actions.setEditingConnectorId(connectorId)}
                  onQueueSync={(connectorId, options) =>
                    void actions.handleQueueSync(connectorId, options)
                  }
                />
              ) : null}

              {activeTab === "synchronization" ? (
                <AdminSyncTab
                  cancellingJobId={state.cancellingJobId}
                  recentJobRows={recentJobRows}
                  onCancelJob={(connectorId, jobId) => void actions.handleCancelSync(connectorId, jobId)}
                  isDraining={state.isDraining}
                  onDrainWorkers={() => void actions.handleWorkerDrain()}
                />
              ) : null}

              {activeTab === "providers" ? (
                <AdminProvidersTab actions={actions} state={state} />
              ) : null}

              {activeTab === "embeddings" ? (
                <AdminEmbeddingsTab actions={actions} state={state} />
              ) : null}

              {activeTab === "users" ? (
                <AdminUsersTab
                  changingUserId={state.changingUserId}
                  deletingUserId={state.deletingUserId}
                  onOpenCreateDialog={() => actions.setIsCreateUserDialogOpen(true)}
                  onChangeUserRole={(user, role) =>
                    void actions.handleChangeUserRole(user, role)
                  }
                  onOpenDeleteUser={(user) => actions.setPendingUserDelete(user)}
                />
              ) : null}
            </div>
            )}

        <AdminCreateConnectorDialog
          open={state.isCreateDialogOpen}
          onClose={actions.closeCreateDialog}
          selectedPlugin={selectedPlugin}
          isCreating={state.isCreating}
          pluginOptions={pluginOptions}
          createSubmitAction={state.createSubmitAction}
          oauthErrorMessage={state.oauthErrorMessage}
          onPluginChange={(value) => {
            actions.clearOauthError();
            actions.setSelectedPluginId(value);
          }}
          onSubmit={actions.handleCreateConnector}
          onCancel={actions.closeCreateDialog}
        />

        <AdminConnectorDetailsDialog
          open={selectedConnector !== null}
          onClose={actions.closeConnectorDetailsDialog}
          cancellingJobId={state.cancellingJobId}
          connector={selectedConnector}
          connectingConnectorId={state.connectingConnectorId}
          oauthErrorMessage={state.oauthErrorMessage}
          onCancelSync={actions.handleCancelSync}
          onConnectPlugin={actions.handleConnectPlugin}
        />

        <AdminEditConnectorDialog
          open={editingConnector !== null}
          onClose={actions.closeEditConnectorDialog}
          connector={editingConnector}
          plugin={
            editingConnector?.plugin ??
            adminPageContextValue.data.plugins.find((plugin) => plugin.plugin_id === editingConnector?.plugin_id) ??
            null
          }
          activeGoogleDriveFolderAction={state.activeGoogleDriveFolderAction}
          savingConnectorId={state.savingConnectorId}
          connectingConnectorId={state.connectingConnectorId}
          oauthErrorMessage={state.oauthErrorMessage}
          onAddGoogleDriveFolder={actions.handleAddGoogleDriveFolder}
          onConnectPlugin={actions.handleConnectPlugin}
          onRemoveGoogleDriveFolder={actions.handleRemoveGoogleDriveFolder}
          onSyncGoogleDriveFolder={actions.handleSyncGoogleDriveFolder}
          onSubmit={(event) =>
            void actions.handleUpdateConnector(event, editingConnector as ConnectorRecord)
          }
          onCancel={actions.closeEditConnectorDialog}
        />
        <AdminCreateUserDialog
          open={state.isCreateUserDialogOpen}
          onClose={() => actions.setIsCreateUserDialogOpen(false)}
          isCreatingUser={state.isCreatingUser}
          onSubmit={actions.handleCreateUser}
          onCancel={() => actions.setIsCreateUserDialogOpen(false)}
        />

        <AdminDeleteUserDialog
          open={state.pendingUserDelete !== null}
          onClose={() => actions.setPendingUserDelete(null)}
          pendingUserEmail={state.pendingUserDelete?.email ?? ""}
          onConfirm={async () => {
            if (!state.pendingUserDelete) {
              return;
            }

            await actions.handleDeleteUser(state.pendingUserDelete);
          }}
        />
          </main>
        </div>
      </div>
    </AdminPageProvider>
  );
}
