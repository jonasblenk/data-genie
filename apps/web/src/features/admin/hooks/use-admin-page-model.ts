import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  addGoogleDriveFolder,
  cancelConnectorSyncJob,
  createConnector,
  removeGoogleDriveFolder,
  startConnectorPluginAuth,
  type ConnectorCredentialAuthKind,
  type ConnectorDashboardData,
  type ConnectorPluginRecord,
  type ConnectorRecord,
  getApiBaseUrl,
  syncGoogleDriveFolder,
  triggerConnectorSync,
  triggerWorkerDrain,
  updateConnector,
} from "@/lib/api";
import { useAuthCredentialsVersion } from "@/lib/auth";
import { getEnabledDevAuthActorProfile, useDevAuthActorId } from "@/lib/dev-auth";
import { getDictionary, type Locale } from "@/lib/i18n";
import {
  buildConnectorConfigFromForm,
  hasValidCredentialInput,
  type FlashState,
} from "../connectors/connector-form";
import { getPluginExtraString, localizeConnector, localizePlugin } from "../connectors/plugin-i18n";
import { buildEmptyEmbeddingSettings, buildEmptyLlmProviderRegistry, buildEmptyOperationsSummary } from "../utils/admin-defaults";
import { buildRecentJobRows } from "../utils/admin-jobs";
import { adminDashboardQueryKey, adminDashboardQueryOptions } from "./admin-dashboard-query";
import { useAdminAiSettings } from "./use-admin-ai-settings";
import { useAdminUsers } from "./use-admin-users";

export type ActionMessages = {
  errorBody: string;
  errorTitle: string;
  successBody: string;
  successTitle: string;
};

const DEFAULT_PLUGIN_AUTH_ERROR_TITLE = "Connector authorization failed";
const DEFAULT_PLUGIN_AUTH_ERROR_BODY =
  "The connector authorization flow could not be started right now.";
const DEFAULT_FOLDER_VALIDATION_TITLE = "Folder ID required";
const DEFAULT_FOLDER_VALIDATION_BODY = "Enter a folder ID before submitting the folder action.";
const DEFAULT_FOLDER_ADDED_TITLE = "Folder added";
const DEFAULT_FOLDER_ADDED_BODY =
  "The folder was added to this connector. Queue a sync when you want to ingest it.";
const DEFAULT_FOLDER_ADD_ERROR_TITLE = "Folder add failed";
const DEFAULT_FOLDER_ADD_ERROR_BODY =
  "The folder could not be added right now. Check the connector service connection and try again.";
const DEFAULT_FOLDER_SYNC_QUEUED_TITLE = "Folder sync queued";
const DEFAULT_FOLDER_SYNC_QUEUED_BODY = "A folder sync was queued from the folder management flow.";
const DEFAULT_FOLDER_SYNC_ERROR_TITLE = "Folder sync failed";
const DEFAULT_FOLDER_SYNC_ERROR_BODY =
  "The folder sync could not be queued right now. Check the connector service connection and try again.";
const DEFAULT_FOLDER_REMOVED_TITLE = "Folder removed";
const DEFAULT_FOLDER_REMOVED_BODY =
  "The folder was removed and a cleanup sync was queued to remove stale indexed documents.";
const DEFAULT_FOLDER_REMOVE_ERROR_TITLE = "Folder remove failed";
const DEFAULT_FOLDER_REMOVE_ERROR_BODY =
  "The folder could not be removed right now. Check the connector service connection and try again.";

const initialDashboardData = {
  apiBaseUrl: getApiBaseUrl(),
  apiOnline: false,
  authDenied: false,
  plugins: [],
  connectors: [],
  workerDrains: [],
  operationsSummary: buildEmptyOperationsSummary(),
  queuedJobs: 0,
  llmProviderRegistry: buildEmptyLlmProviderRegistry(),
  embeddingSettings: buildEmptyEmbeddingSettings(),
  users: [],
} satisfies ConnectorDashboardData;

function getFolderFlashString(
  plugin: ConnectorPluginRecord | null,
  path: readonly string[],
  fallback: string,
): string {
  return getPluginExtraString(plugin, ["admin", "folder_flash", ...path]) ?? fallback;
}

export function useAdminPageModel(locale: Locale) {
  const queryClient = useQueryClient();
  const devAuthActorId = useDevAuthActorId();
  const authCredentialsVersion = useAuthCredentialsVersion();
  const devAuthActor = getEnabledDevAuthActorProfile(devAuthActorId);
  const dict = getDictionary(locale);

  const [selectedPluginId, setSelectedPluginId] = useState<string>("");
  const [flash, setFlash] = useState<FlashState | null>(null);
  const [isCreateDialogOpen, setIsCreateDialogOpen] = useState(false);
  const [selectedConnectorId, setSelectedConnectorId] = useState<string | null>(null);
  const [editingConnectorId, setEditingConnectorId] = useState<string | null>(null);
  const [createSubmitAction, setCreateSubmitAction] = useState<
    "create" | "create-and-connect" | null
  >(null);
  const [connectingConnectorId, setConnectingConnectorId] = useState<string | null>(null);
  const [oauthErrorMessage, setOauthErrorMessage] = useState<string | null>(null);
  const [activeGoogleDriveFolderAction, setActiveGoogleDriveFolderAction] = useState<string | null>(null);
  const adminDashboardQuery = useQuery(
    adminDashboardQueryOptions({
      authCredentialsVersion,
      devAuthActorId,
    }),
  );
  const data = adminDashboardQuery.data ?? initialDashboardData;
  const localizedPlugins = useMemo(
    () => data.plugins.map((plugin) => localizePlugin(plugin, locale)),
    [data.plugins, locale],
  );
  const pluginsById = useMemo(
    () => new Map(localizedPlugins.map((plugin) => [String(plugin.plugin_id), plugin])),
    [localizedPlugins],
  );
  const localizedConnectors = useMemo(
    () => data.connectors.map((connector) => localizeConnector(connector, pluginsById, locale)),
    [data.connectors, pluginsById, locale],
  );
  const localizedData = useMemo(
    () => ({
      ...data,
      plugins: localizedPlugins,
      connectors: localizedConnectors,
    }),
    [data, localizedPlugins, localizedConnectors],
  );
  const adminAccessRequired = devAuthActor ? !devAuthActor.isAdmin : adminDashboardQuery.isPending || data.authDenied;

  useEffect(() => {
    if (localizedData.plugins.length === 0) {
      return;
    }
    if (!localizedData.plugins.some((plugin) => String(plugin.plugin_id) === selectedPluginId)) {
      setSelectedPluginId(String(localizedData.plugins[0].plugin_id));
    }
  }, [localizedData.plugins, selectedPluginId]);

  const pluginOptions = localizedData.plugins.map((plugin) => ({
    value: String(plugin.plugin_id),
    label: plugin.label,
  }));
  const selectedPlugin =
    localizedData.plugins.find((plugin) => String(plugin.plugin_id) === selectedPluginId) ??
    localizedData.plugins[0] ??
    null;

  const selectedConnector =
    selectedConnectorId === null
      ? null
      : localizedData.connectors.find((connector) => connector.id === selectedConnectorId) ?? null;
  const editingConnector =
    editingConnectorId === null
      ? null
      : localizedData.connectors.find((connector) => connector.id === editingConnectorId) ?? null;

  const recentJobRows = useMemo(() => buildRecentJobRows(localizedData.connectors), [localizedData.connectors]);
  const adminPageContextValue = useMemo(
    () => ({ adminAccessRequired, data: localizedData, dict, locale }),
    [adminAccessRequired, localizedData, dict, locale],
  );

  function reloadDashboard() {
    void queryClient.invalidateQueries({
      queryKey: adminDashboardQueryKey,
    });
  }

  function clearOauthError() {
    setOauthErrorMessage(null);
  }

  async function runAdminAction<T>({
    action,
    messages,
    onSuccess,
  }: {
    action: () => Promise<T>;
    messages: ActionMessages;
    onSuccess?: (result: T) => void;
  }) {
    if (adminAccessRequired) {
      return false;
    }

    setFlash(null);

    try {
      const result = await action();
      onSuccess?.(result);
      setFlash({
        title: messages.successTitle,
        body: messages.successBody,
        tone: "success",
      });
      reloadDashboard();
      return true;
    } catch {
      setFlash({
        title: messages.errorTitle,
        body: messages.errorBody,
        tone: "error",
      });
      return false;
    }
  }

  const queueSyncMutation = useMutation({
    mutationFn: ({ connectorId, options }: { connectorId: string; options?: { fullSync?: boolean } }) =>
      triggerConnectorSync(connectorId, options),
  });
  const workerDrainMutation = useMutation({
    mutationFn: () => triggerWorkerDrain(1),
  });
  const cancelSyncJobMutation = useMutation({
    mutationFn: ({ connectorId, jobId }: { connectorId: string; jobId: string }) =>
      cancelConnectorSyncJob(connectorId, jobId),
  });
  const createConnectorMutation = useMutation({
    mutationFn: (input: Parameters<typeof createConnector>[0]) => createConnector(input),
  });
  const updateConnectorMutation = useMutation({
    mutationFn: (input: Parameters<typeof updateConnector>[0]) => updateConnector(input),
  });
  const addGoogleDriveFolderMutation = useMutation({
    mutationFn: ({ connectorId, pluginId, folderId }: { connectorId: string; pluginId: string; folderId: string }) =>
      addGoogleDriveFolder(connectorId, pluginId, folderId),
  });
  const syncGoogleDriveFolderMutation = useMutation({
    mutationFn: ({ connectorId, pluginId, folderId }: { connectorId: string; pluginId: string; folderId: string }) =>
      syncGoogleDriveFolder(connectorId, pluginId, folderId),
  });
  const removeGoogleDriveFolderMutation = useMutation({
    mutationFn: ({ connectorId, pluginId, folderId }: { connectorId: string; pluginId: string; folderId: string }) =>
      removeGoogleDriveFolder(connectorId, pluginId, folderId),
  });

  async function startPluginAuthFlow(connectorId: string, pluginId: string) {
    const redirectUri = `${window.location.origin}/auth/callback?pluginId=${encodeURIComponent(pluginId)}&connectorId=${encodeURIComponent(connectorId)}`;
    const response = await startConnectorPluginAuth(connectorId, pluginId, redirectUri);
    window.location.assign(response.authorization_url);
  }

  async function handleCreateConnector(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (adminAccessRequired) {
      return;
    }

    setFlash(null);
    setOauthErrorMessage(null);
    const submitter = (event.nativeEvent as SubmitEvent).submitter;
    const submitAction =
      submitter instanceof HTMLButtonElement && submitter.value === "create-and-connect"
        ? "create-and-connect"
        : "create";
    setCreateSubmitAction(submitAction);

    const form = event.currentTarget;
    const formData = new FormData(form);
    const connectorName = String(formData.get("connectorName") ?? "").trim();
    const authKind = String(formData.get("authKind") ?? "").trim() as
      | ConnectorCredentialAuthKind
      | "";
    const credentialValue = String(formData.get("credentialValue") ?? "").trim();
    if (!selectedPlugin) {
      setCreateSubmitAction(null);
      return;
    }
    const configJson = buildConnectorConfigFromForm({
      plugin: selectedPlugin,
      formData,
      validationTitle: dict.connectorsPage.connectorForms.validationTitle,
    });

    if (!configJson.ok) {
      setFlash(configJson.flash);
      return;
    }

    if (!hasValidCredentialInput(authKind, credentialValue, selectedPlugin)) {
      setFlash({
        title: dict.connectorsPage.flash.invalidCredentialTitle,
        body: dict.connectorsPage.flash.invalidCredentialBody,
        tone: "error",
      });
      return;
    }

    try {
      const connector = await createConnectorMutation.mutateAsync({
        pluginId: selectedPlugin.plugin_id,
        name: connectorName,
        configJson: configJson.value,
        credential: authKind && credentialValue ? { authKind, credentialValue } : undefined,
      });

      if (submitAction === "create-and-connect" && selectedPlugin.auth.connect_after_create) {
        try {
          await startPluginAuthFlow(connector.id, String(selectedPlugin.plugin_id));
          return;
        } catch (error) {
          const message =
            error instanceof Error
              ? error.message
              : (
                  getPluginExtraString(selectedPlugin, ["admin", "auth", "start_error_body"]) ??
                  DEFAULT_PLUGIN_AUTH_ERROR_BODY
                );
          setOauthErrorMessage(message);
          setIsCreateDialogOpen(false);
          setSelectedConnectorId(connector.id);
          setFlash({
            title:
              getPluginExtraString(selectedPlugin, ["admin", "auth", "start_error_title"]) ??
              DEFAULT_PLUGIN_AUTH_ERROR_TITLE,
            body: message,
            tone: "error",
          });
          reloadDashboard();
          return;
        }
      }

      form.reset();
      setSelectedPluginId(String(data.plugins[0]?.plugin_id ?? ""));
      setIsCreateDialogOpen(false);
      setFlash({
        title: dict.connectorsPage.flash.createdTitle,
        body: dict.connectorsPage.flash.createdBody,
        tone: "success",
      });
      reloadDashboard();
    } catch {
      setFlash({
        title: dict.connectorsPage.flash.createErrorTitle,
        body: dict.connectorsPage.flash.createErrorBody,
        tone: "error",
      });
    } finally {
      setCreateSubmitAction(null);
    }
  }

  async function handleUpdateConnector(
    event: React.FormEvent<HTMLFormElement>,
    connector: ConnectorRecord,
  ) {
    event.preventDefault();
    if (adminAccessRequired) {
      return;
    }

    setFlash(null);

    const formData = new FormData(event.currentTarget);
    const connectorName = String(formData.get("connectorName") ?? "").trim();
    const authKind = String(formData.get("authKind") ?? "").trim() as
      | ConnectorCredentialAuthKind
      | "";
    const credentialValue = String(formData.get("credentialValue") ?? "").trim();
    const keepExistingStoredCredential = Boolean(
      connector.credential &&
        connector.credential.has_value &&
        connector.credential.auth_kind === authKind &&
        !credentialValue,
    );
    const connectorPlugin =
      connector.plugin ??
      data.plugins.find((plugin) => String(plugin.plugin_id) === connector.plugin_id) ??
      null;
    if (!connectorPlugin) {
      return;
    }
    const configJson = buildConnectorConfigFromForm({
      plugin: connectorPlugin,
      formData,
      existingConfig: connector.config_json,
      validationTitle: dict.connectorsPage.connectorForms.validationTitle,
    });

    if (!configJson.ok) {
      setFlash(configJson.flash);
      return;
    }
    if (
      !keepExistingStoredCredential &&
      !hasValidCredentialInput(
        authKind,
        credentialValue,
        connectorPlugin,
      )
    ) {
      setFlash({
        title: dict.connectorsPage.flash.invalidCredentialTitle,
        body: dict.connectorsPage.flash.invalidCredentialBody,
        tone: "error",
      });
      return;
    }

    try {
      await updateConnectorMutation.mutateAsync({
        connectorId: connector.id,
        name: connectorName,
        configJson: configJson.value,
        credential: authKind && credentialValue ? { authKind, credentialValue } : undefined,
      });
      setEditingConnectorId(null);
      setFlash({
        title: dict.connectorsPage.flash.updatedTitle,
        body: dict.connectorsPage.flash.updatedBody,
        tone: "success",
      });
      reloadDashboard();
    } catch {
      setFlash({
        title: dict.connectorsPage.flash.updateErrorTitle,
        body: dict.connectorsPage.flash.updateErrorBody,
        tone: "error",
      });
    }
  }

  async function handleQueueSync(connectorId: string, options?: { fullSync?: boolean }) {
    await runAdminAction({
      action: () => queueSyncMutation.mutateAsync({ connectorId, options }),
      messages: {
        successTitle: options?.fullSync
          ? dict.connectorsPage.flash.fullQueuedTitle
          : dict.connectorsPage.flash.queuedTitle,
        successBody: options?.fullSync
          ? dict.connectorsPage.flash.fullQueuedBody
          : dict.connectorsPage.flash.queuedBody,
        errorTitle: dict.connectorsPage.flash.errorTitle,
        errorBody: dict.connectorsPage.flash.errorBody,
      },
    });
  }

  async function handleConnectPlugin(connectorId: string) {
    if (adminAccessRequired) {
      return;
    }

    const connectorPlugin =
      localizedData.connectors.find((connector) => connector.id === connectorId)?.plugin ?? null;
    const pluginId = connectorPlugin?.plugin_id;
    if (!pluginId) {
      return;
    }
    setFlash(null);
    setOauthErrorMessage(null);
    setConnectingConnectorId(connectorId);

    try {
      await startPluginAuthFlow(connectorId, String(pluginId));
    } catch (error) {
      const message =
        error instanceof Error
          ? error.message
          : (
              getPluginExtraString(connectorPlugin, ["admin", "auth", "start_error_body"]) ??
              DEFAULT_PLUGIN_AUTH_ERROR_BODY
            );
      setOauthErrorMessage(message);
      setFlash({
        title:
          getPluginExtraString(connectorPlugin, ["admin", "auth", "start_error_title"]) ??
          DEFAULT_PLUGIN_AUTH_ERROR_TITLE,
        body: message,
        tone: "error",
      });
      setConnectingConnectorId(null);
    }
  }

  async function handleCancelSync(connectorId: string, jobId: string) {
    if (adminAccessRequired) {
      return;
    }

    setFlash(null);

    try {
      const syncJob = await cancelSyncJobMutation.mutateAsync({ connectorId, jobId });
      const cancelledImmediately = syncJob.status === "cancelled";
      setFlash({
        title: cancelledImmediately
          ? dict.connectorsPage.flash.cancelledTitle
          : dict.connectorsPage.flash.stopRequestedTitle,
        body: cancelledImmediately
          ? dict.connectorsPage.flash.cancelledBody
          : dict.connectorsPage.flash.stopRequestedBody,
        tone: "success",
      });
      reloadDashboard();
    } catch {
      setFlash({
        title: dict.connectorsPage.flash.stopErrorTitle,
        body: dict.connectorsPage.flash.stopErrorBody,
        tone: "error",
      });
    }
  }

  async function handleWorkerDrain() {
    await runAdminAction({
      action: () => workerDrainMutation.mutateAsync(),
      messages: {
        successTitle: dict.connectorsPage.flash.drainTitle,
        successBody: dict.connectorsPage.flash.drainBody,
        errorTitle: dict.connectorsPage.flash.drainErrorTitle,
        errorBody: dict.connectorsPage.flash.drainErrorBody,
      },
    });
  }

  async function handleAddGoogleDriveFolder(connectorId: string, folderId: string) {
    const connectorPlugin = localizedData.connectors.find((connector) => connector.id === connectorId)?.plugin ?? null;
    const pluginId = connectorPlugin?.plugin_id;
    if (!pluginId) {
      return false;
    }
    const normalizedFolderId = folderId.trim();
    if (!normalizedFolderId) {
      setFlash({
        title: getFolderFlashString(
          connectorPlugin,
          ["validation_title"],
          DEFAULT_FOLDER_VALIDATION_TITLE,
        ),
        body: getFolderFlashString(
          connectorPlugin,
          ["validation_body"],
          DEFAULT_FOLDER_VALIDATION_BODY,
        ),
        tone: "error",
      });
      return false;
    }

    setActiveGoogleDriveFolderAction(`add:${connectorId}`);
    try {
      const ok = await runAdminAction({
        action: () => addGoogleDriveFolderMutation.mutateAsync({ connectorId, pluginId, folderId: normalizedFolderId }),
        messages: {
          successTitle: getFolderFlashString(
            connectorPlugin,
            ["added_title"],
            DEFAULT_FOLDER_ADDED_TITLE,
          ),
          successBody: getFolderFlashString(
            connectorPlugin,
            ["added_body"],
            DEFAULT_FOLDER_ADDED_BODY,
          ),
          errorTitle: getFolderFlashString(
            connectorPlugin,
            ["add_error_title"],
            DEFAULT_FOLDER_ADD_ERROR_TITLE,
          ),
          errorBody: getFolderFlashString(
            connectorPlugin,
            ["add_error_body"],
            DEFAULT_FOLDER_ADD_ERROR_BODY,
          ),
        },
      });
      return ok;
    } finally {
      setActiveGoogleDriveFolderAction(null);
    }
  }

  async function handleSyncGoogleDriveFolder(connectorId: string, folderId: string) {
    const connectorPlugin = localizedData.connectors.find((connector) => connector.id === connectorId)?.plugin ?? null;
    const pluginId = connectorPlugin?.plugin_id;
    if (!pluginId) {
      return;
    }
    setActiveGoogleDriveFolderAction(`sync:${connectorId}:${folderId}`);
    try {
      await runAdminAction({
        action: () => syncGoogleDriveFolderMutation.mutateAsync({ connectorId, pluginId, folderId }),
        messages: {
          successTitle: getFolderFlashString(
            connectorPlugin,
            ["sync_queued_title"],
            DEFAULT_FOLDER_SYNC_QUEUED_TITLE,
          ),
          successBody: getFolderFlashString(
            connectorPlugin,
            ["sync_queued_body"],
            DEFAULT_FOLDER_SYNC_QUEUED_BODY,
          ),
          errorTitle: getFolderFlashString(
            connectorPlugin,
            ["sync_error_title"],
            DEFAULT_FOLDER_SYNC_ERROR_TITLE,
          ),
          errorBody: getFolderFlashString(
            connectorPlugin,
            ["sync_error_body"],
            DEFAULT_FOLDER_SYNC_ERROR_BODY,
          ),
        },
      });
    } finally {
      setActiveGoogleDriveFolderAction(null);
    }
  }

  async function handleRemoveGoogleDriveFolder(connectorId: string, folderId: string) {
    const connectorPlugin = localizedData.connectors.find((connector) => connector.id === connectorId)?.plugin ?? null;
    const pluginId = connectorPlugin?.plugin_id;
    if (!pluginId) {
      return;
    }
    setActiveGoogleDriveFolderAction(`remove:${connectorId}:${folderId}`);
    try {
      await runAdminAction({
        action: () => removeGoogleDriveFolderMutation.mutateAsync({ connectorId, pluginId, folderId }),
        messages: {
          successTitle: getFolderFlashString(
            connectorPlugin,
            ["removed_title"],
            DEFAULT_FOLDER_REMOVED_TITLE,
          ),
          successBody: getFolderFlashString(
            connectorPlugin,
            ["removed_body"],
            DEFAULT_FOLDER_REMOVED_BODY,
          ),
          errorTitle: getFolderFlashString(
            connectorPlugin,
            ["remove_error_title"],
            DEFAULT_FOLDER_REMOVE_ERROR_TITLE,
          ),
          errorBody: getFolderFlashString(
            connectorPlugin,
            ["remove_error_body"],
            DEFAULT_FOLDER_REMOVE_ERROR_BODY,
          ),
        },
      });
    } finally {
      setActiveGoogleDriveFolderAction(null);
    }
  }

  const aiSettings = useAdminAiSettings(dict, adminAccessRequired, runAdminAction, data, setFlash);
  const users = useAdminUsers(dict, runAdminAction);

  return {
    actions: {
      closeDiscoveredProviderModelsDialog: () => aiSettings.setDiscoveredProviderModelsDialog(null),
      clearOauthError,
      closeConnectorDetailsDialog: () => {
        setSelectedConnectorId(null);
        clearOauthError();
      },
      closeCreateDialog: () => {
        setIsCreateDialogOpen(false);
        clearOauthError();
      },
      closeEditConnectorDialog: () => {
        setEditingConnectorId(null);
        clearOauthError();
      },
      handleChangeUserRole: users.handleChangeUserRole,
      handleConnectPlugin,
      handleCreateConnector,
      handleCreateUser: users.handleCreateUser,
      handleDeleteUser: users.handleDeleteUser,
      handleDiscoverProviderModels: aiSettings.handleDiscoverProviderModels,
      handleImportDiscoveredProviderModels: aiSettings.handleImportDiscoveredProviderModels,
      handleAddGoogleDriveFolder,
      handleCancelSync,
      handleQueueSync,
      handleRemoveGoogleDriveFolder,
      handleSaveEmbeddingSettings: aiSettings.handleSaveEmbeddingSettings,
      handleSaveProviderRegistry: aiSettings.handleSaveProviderRegistry,
      handleSyncGoogleDriveFolder,
      handleUpdateConnector,
      handleWorkerDrain,
      setSelectedPluginId,
      setEmbeddingDraft: aiSettings.setEmbeddingDraft,
      setEditingConnectorId,
      setIsCreateDialogOpen,
      setIsCreateUserDialogOpen: users.setIsCreateUserDialogOpen,
      setPendingUserDelete: users.setPendingUserDelete,
      setProviderRegistryDraft: aiSettings.setProviderRegistryDraft,
      setSelectedConnectorId,
    },
    adminPageContextValue,
    aiSettings,
    pluginOptions,
    dict,
    editingConnector,
    flash,
    recentJobRows,
    selectedPlugin,
    selectedConnector,
    state: {
      ...aiSettings.state,
      ...users.state,
      connectingConnectorId,
      selectedPluginId,
      createSubmitAction,
      discoveredProviderModelsDialog: aiSettings.discoveredProviderModelsDialog,
      isCreateDialogOpen,
      isCreateUserDialogOpen: users.isCreateUserDialogOpen,
      isCreating: createConnectorMutation.isPending,
      embeddingDraft: aiSettings.embeddingDraft,
      isDraining: workerDrainMutation.isPending,
      oauthErrorMessage,
      pendingUserDelete: users.pendingUserDelete,
      providerRegistryDraft: aiSettings.providerRegistryDraft,
      savingConnectorId:
        updateConnectorMutation.isPending ? updateConnectorMutation.variables?.connectorId ?? null : null,
      activeGoogleDriveFolderAction,
      cancellingJobId:
        cancelSyncJobMutation.isPending ? cancelSyncJobMutation.variables?.jobId ?? null : null,
      syncingConnectorId:
        queueSyncMutation.isPending ? queueSyncMutation.variables?.connectorId ?? null : null,
    },
    users,
  };
}
