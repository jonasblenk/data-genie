import { useEffect, useId, useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { InputField } from "@/components/input-field";
import { SettingsField } from "@/components/settings-field";
import { AppSelect } from "@/components/app-select";
import { Button } from "@/components/ui/button";
import { DialogShell } from "@/components/ui/dialog";
import { listGoogleDriveFolders, type ConnectorPluginRecord, type ConnectorRecord } from "@/lib/api";
import { readGoogleDriveFolderIds } from "../connectors/google-drive-folders";
import { getConnectorPlugin, supportsFolderManagement } from "../connectors/plugin-capabilities";
import { useAdminPageContext } from "../admin-context";
import { getPluginExtraString } from "../connectors/plugin-i18n";
import {
  buildCredentialAuthKindOptions,
  getInitialCredentialAuthKind,
  renderConnectorFields,
} from "../connectors/connector-form";
import { DialogActions, PluginOauthCard } from "./connector-dialog-sections";

const DEFAULT_PLUGIN_AUTH_CARD_TITLE = "Connector authorization";
const DEFAULT_PLUGIN_AUTH_CARD_BODY =
  "Use the plugin authorization flow to connect this workspace-owned integration.";
const DEFAULT_PLUGIN_AUTH_BUSY_LABEL = "Connecting...";
const DEFAULT_PLUGIN_AUTH_ERROR_TITLE = "Connector authorization failed";
const DEFAULT_PLUGIN_AUTH_CONNECT_LABEL = "Connect";
const DEFAULT_PLUGIN_AUTH_RECONNECT_LABEL = "Reconnect";
const DEFAULT_FOLDER_MANAGEMENT_TITLE = "Folder management";
const DEFAULT_FOLDER_MANAGEMENT_DESCRIPTION =
  "Add or remove individual folders for this connector and queue folder-level syncs when needed.";
const DEFAULT_ADD_FOLDER_LABEL = "Folder ID";
const DEFAULT_ADD_FOLDER_PLACEHOLDER = "1AbCdEfGhIjKlMnOpQrStUvWxYz";
const DEFAULT_ADD_FOLDER_ACTION_LABEL = "Add folder";
const DEFAULT_ADD_FOLDER_BUSY_LABEL = "Adding folder...";
const DEFAULT_EMPTY_FOLDERS_LABEL = "No individual folders are configured yet for this connector.";
const DEFAULT_SYNC_FOLDER_ACTION_LABEL = "Sync";
const DEFAULT_SYNC_FOLDER_BUSY_LABEL = "Syncing...";
const DEFAULT_REMOVE_FOLDER_ACTION_LABEL = "Remove";
const DEFAULT_REMOVE_FOLDER_BUSY_LABEL = "Removing...";
const DEFAULT_FOLDER_LOADING_LABEL = "Loading folder names...";
const DEFAULT_FOLDER_LOOKUP_ERROR_LABEL = "Folder names could not be loaded right now.";
export function AdminEditConnectorDialog({
  open,
  onClose,
  connector,
  plugin,
  activeGoogleDriveFolderAction,
  savingConnectorId,
  connectingConnectorId,
  oauthErrorMessage,
  onAddGoogleDriveFolder,
  onConnectPlugin,
  onRemoveGoogleDriveFolder,
  onSyncGoogleDriveFolder,
  onSubmit,
  onCancel,
}: {
  open: boolean;
  onClose: () => void;
  connector: ConnectorRecord | null;
  plugin: ConnectorPluginRecord | null;
  activeGoogleDriveFolderAction: string | null;
  savingConnectorId: string | null;
  connectingConnectorId: string | null;
  oauthErrorMessage: string | null;
  onAddGoogleDriveFolder: (connectorId: string, folderId: string) => Promise<boolean>;
  onConnectPlugin: (connectorId: string) => Promise<void>;
  onRemoveGoogleDriveFolder: (connectorId: string, folderId: string) => Promise<void>;
  onSyncGoogleDriveFolder: (connectorId: string, folderId: string) => Promise<void>;
  onSubmit: (event: React.FormEvent<HTMLFormElement>) => void;
  onCancel: () => void;
}) {
  const { adminAccessRequired, dict } = useAdminPageContext();

  if (!connector) {
    return (
      <DialogShell
        open={open}
        onClose={onClose}
        title={dict.connectorsPage.editForm.title}
        description={dict.connectorsPage.editForm.description}
      >
        {null}
      </DialogShell>
    );
  }

  const isSaving = savingConnectorId === connector.id;
  const formId = useId();
  const connectorPlugin = plugin ?? getConnectorPlugin(connector);
  const folderManagementEnabled = supportsFolderManagement(connectorPlugin);
  const googleDriveFolderIds = folderManagementEnabled ? readGoogleDriveFolderIds(connector) : [];
  const addActionKey = `add:${connector.id}`;
  const [googleDriveFolderInput, setGoogleDriveFolderInput] = useState("");
  const [credentialValue, setCredentialValue] = useState(connector.credential?.env_ref ?? "");
  const [authKind, setAuthKind] = useState(() =>
    plugin ? getInitialCredentialAuthKind(plugin, connector.credential?.auth_kind) : "",
  );
  useEffect(() => {
    setCredentialValue(connector.credential?.env_ref ?? "");
    setAuthKind(plugin ? getInitialCredentialAuthKind(plugin, connector.credential?.auth_kind) : "");
  }, [connector, connector.id, connector.credential?.env_ref, connector.credential?.auth_kind, plugin]);

  const googleDriveFoldersQuery = useQuery({
    queryKey: ["google-drive-folders", connector.id],
    queryFn: () => listGoogleDriveFolders(connector.id, String(connectorPlugin?.plugin_id ?? connector.plugin_id)),
    enabled: open && folderManagementEnabled,
  });
  const googleDriveFolders = googleDriveFoldersQuery.data ?? [];
  const googleDriveFolderMap = new Map(googleDriveFolders.map((folder) => [folder.folder_id, folder]));
  const oauthTitle =
    getPluginExtraString(plugin, ["admin", "auth", "card_title"]) ??
    DEFAULT_PLUGIN_AUTH_CARD_TITLE;
  const oauthBody =
    getPluginExtraString(plugin, ["admin", "auth", "card_body"]) ??
    DEFAULT_PLUGIN_AUTH_CARD_BODY;
  const oauthBusyLabel =
    getPluginExtraString(plugin, ["admin", "auth", "connect_busy_label"]) ??
    DEFAULT_PLUGIN_AUTH_BUSY_LABEL;
  const oauthErrorTitle =
    getPluginExtraString(plugin, ["admin", "auth", "start_error_title"]) ??
    DEFAULT_PLUGIN_AUTH_ERROR_TITLE;
  const folderManagementTitle =
    getPluginExtraString(plugin, ["admin", "folder_management", "title"]) ??
    DEFAULT_FOLDER_MANAGEMENT_TITLE;
  const folderManagementDescription =
    getPluginExtraString(plugin, ["admin", "folder_management", "description"]) ??
    DEFAULT_FOLDER_MANAGEMENT_DESCRIPTION;
  const addFolderLabel =
    getPluginExtraString(plugin, ["admin", "folder_management", "add_label"]) ??
    DEFAULT_ADD_FOLDER_LABEL;
  const addFolderPlaceholder =
    getPluginExtraString(plugin, ["admin", "folder_management", "add_placeholder"]) ??
    DEFAULT_ADD_FOLDER_PLACEHOLDER;
  const addFolderActionLabel =
    getPluginExtraString(plugin, ["admin", "folder_management", "add_action"]) ??
    DEFAULT_ADD_FOLDER_ACTION_LABEL;
  const addFolderBusyLabel =
    getPluginExtraString(plugin, ["admin", "folder_management", "add_busy_label"]) ??
    DEFAULT_ADD_FOLDER_BUSY_LABEL;
  const emptyFoldersLabel =
    getPluginExtraString(plugin, ["admin", "folder_management", "empty"]) ??
    DEFAULT_EMPTY_FOLDERS_LABEL;
  const syncFolderActionLabel =
    getPluginExtraString(plugin, ["admin", "folder_management", "sync_action"]) ??
    DEFAULT_SYNC_FOLDER_ACTION_LABEL;
  const syncFolderBusyLabel =
    getPluginExtraString(plugin, ["admin", "folder_management", "sync_busy_label"]) ??
    DEFAULT_SYNC_FOLDER_BUSY_LABEL;
  const removeFolderActionLabel =
    getPluginExtraString(plugin, ["admin", "folder_management", "remove_action"]) ??
    DEFAULT_REMOVE_FOLDER_ACTION_LABEL;
  const removeFolderBusyLabel =
    getPluginExtraString(plugin, ["admin", "folder_management", "remove_busy_label"]) ??
    DEFAULT_REMOVE_FOLDER_BUSY_LABEL;
  const folderLoadingLabel =
    getPluginExtraString(plugin, ["admin", "folder_management", "loading"]) ??
    DEFAULT_FOLDER_LOADING_LABEL;
  const folderLookupErrorLabel =
    getPluginExtraString(plugin, ["admin", "folder_management", "lookup_error"]) ??
    DEFAULT_FOLDER_LOOKUP_ERROR_LABEL;
  return (
    <DialogShell
      open={open}
      onClose={onClose}
      title={dict.connectorsPage.editForm.title}
      description={dict.connectorsPage.editForm.description}
      wide
      footer={
        <DialogActions
          cancelLabel={dict.connectorsPage.actions.cancel}
          confirmLabel={dict.connectorsPage.editForm.save}
          confirmBusyLabel={`${dict.connectorsPage.editForm.save}...`}
          disabled={adminAccessRequired || isSaving}
          formId={formId}
          onCancel={onCancel}
        />
      }
    >
      <form id={formId} className="grid min-w-0 gap-5" onSubmit={onSubmit}>
        {/* Identity + Configuration fields + Credentials */}
        <div className="grid min-w-0 gap-4 md:grid-cols-2">
          <InputField
            label={dict.connectorsPage.createForm.connectorName}
            name="connectorName"
            defaultValue={connector.name}
            required
            minLength={3}
            maxLength={255}
            disabled={adminAccessRequired || isSaving}
          />
          {plugin ? renderConnectorFields({
            plugin,
            disabled: adminAccessRequired || isSaving,
            defaultConfig: connector.config_json,
            mode: "edit",
          }) : null}
          {plugin?.auth.kind !== "oauth" && plugin ? (
            <>
              <AppSelect
                label={dict.connectorsPage.createForm.authKind}
                name="authKind"
                value={authKind}
                ariaLabel={dict.connectorsPage.createForm.authKind}
                options={buildCredentialAuthKindOptions({ plugin, dictionary: dict })}
                onChange={(value) => setAuthKind(value as typeof authKind)}
                disabled={adminAccessRequired || isSaving}
              />
              <SettingsField
                name="credentialValue"
                label={dict.connectorsPage.createForm.credentialValue}
                value={credentialValue}
                onChange={setCredentialValue}
                disabled={adminAccessRequired || isSaving}
                placeholder={dict.connectorsPage.createForm.credentialValuePlaceholder}
                hint={
                  connector.credential?.has_value && !connector.credential.env_ref
                    ? dict.connectorsPage.aiAdmin.apiKeyKeepHint
                    : undefined
                }
                maskedValue={
                  connector.credential?.has_value && !connector.credential.env_ref
                    ? "••••••••••••••••"
                    : undefined
                }
                secret
              />
            </>
          ) : null}
        </div>

        {plugin?.auth.kind === "oauth" && (
          <PluginOauthCard
            title={oauthTitle}
            body={oauthBody}
            buttonLabel={
              connectingConnectorId === connector.id
                ? oauthBusyLabel
                : connector.credential?.auth_kind === "oauth_refresh_token"
                  ? (plugin.auth.reconnect_label ?? DEFAULT_PLUGIN_AUTH_RECONNECT_LABEL)
                  : (plugin.auth.connect_label ?? DEFAULT_PLUGIN_AUTH_CONNECT_LABEL)
            }
            disabled={connectingConnectorId === connector.id || adminAccessRequired || isSaving}
            oauthErrorMessage={oauthErrorMessage}
            oauthErrorTitle={oauthErrorTitle}
            onConnect={() => void onConnectPlugin(connector.id)}
          />
        )}

        {/* Google Drive folders */}
        {folderManagementEnabled && (
          <div className="space-y-4 rounded-xl border border-border/50 bg-background/30 p-4">
            <div>
              <p className="text-sm font-semibold text-foreground">
                {folderManagementTitle}
              </p>
              <p className="mt-1 text-sm leading-6 text-muted-foreground">
                {folderManagementDescription}
              </p>
            </div>
            <div className="grid gap-3 md:grid-cols-[minmax(0,1fr)_auto]">
              <InputField
                label={addFolderLabel}
                name="folderId"
                value={googleDriveFolderInput}
                onChange={setGoogleDriveFolderInput}
                disabled={adminAccessRequired || isSaving || activeGoogleDriveFolderAction === addActionKey}
                placeholder={addFolderPlaceholder}
              />
              <Button
                type="submit"
                variant="outline"
                className="self-end"
                disabled={adminAccessRequired || isSaving || activeGoogleDriveFolderAction === addActionKey}
                onClick={async () => {
                  const ok = await onAddGoogleDriveFolder(connector.id, googleDriveFolderInput);
                  if (ok) {
                    setGoogleDriveFolderInput("");
                    void googleDriveFoldersQuery.refetch();
                  }
                }}
              >
                {activeGoogleDriveFolderAction === addActionKey
                  ? addFolderBusyLabel
                  : addFolderActionLabel}
              </Button>
            </div>
            {googleDriveFolderIds.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                {emptyFoldersLabel}
              </p>
            ) : (
              <div className="divide-y divide-border/40 overflow-hidden rounded-xl border border-border/40">
                {googleDriveFolderIds.map((folderId) => {
                  const syncActionKey = `sync:${connector.id}:${folderId}`;
                  const removeActionKey = `remove:${connector.id}:${folderId}`;
                  const folder = googleDriveFolderMap.get(folderId);
                  return (
                    <div
                      key={folderId}
                      className="flex min-w-0 flex-col gap-3 bg-background/40 px-4 py-3 sm:flex-row sm:items-center sm:justify-between"
                    >
                      <div className="min-w-0 flex-1">
                        {folder?.web_view_link ? (
                          <a
                            href={folder.web_view_link}
                            target="_blank"
                            rel="noreferrer"
                            className="break-all text-sm font-medium text-foreground underline decoration-border underline-offset-4 transition-colors hover:text-primary"
                          >
                            {folder?.name ?? folderId}
                          </a>
                        ) : (
                          <p className="break-all text-sm font-medium text-foreground">
                            {folder?.name ?? folderId}
                          </p>
                        )}
                        {folder?.name ? (
                          <p className="mt-0.5 break-all font-mono text-[11px] text-muted-foreground">
                            {folderId}
                          </p>
                        ) : null}
                      </div>
                      <div className="flex shrink-0 flex-wrap gap-2">
                        <Button
                          type="button"
                          variant="outline"
                          disabled={
                            adminAccessRequired ||
                            isSaving ||
                            activeGoogleDriveFolderAction === syncActionKey
                          }
                          onClick={async () => {
                            await onSyncGoogleDriveFolder(connector.id, folderId);
                            void googleDriveFoldersQuery.refetch();
                          }}
                        >
                          {activeGoogleDriveFolderAction === syncActionKey
                            ? syncFolderBusyLabel
                            : syncFolderActionLabel}
                        </Button>
                        <Button
                          type="button"
                          variant="outline"
                          disabled={
                            adminAccessRequired ||
                            isSaving ||
                            activeGoogleDriveFolderAction === removeActionKey
                          }
                          onClick={async () => {
                            await onRemoveGoogleDriveFolder(connector.id, folderId);
                            void googleDriveFoldersQuery.refetch();
                          }}
                        >
                          {activeGoogleDriveFolderAction === removeActionKey
                            ? removeFolderBusyLabel
                            : removeFolderActionLabel}
                        </Button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
            {googleDriveFoldersQuery.isLoading ? (
              <p className="text-sm text-muted-foreground">
                {folderLoadingLabel}
              </p>
            ) : null}
            {googleDriveFoldersQuery.isError ? (
              <p className="text-sm text-muted-foreground">
                {folderLookupErrorLabel}
              </p>
            ) : null}
          </div>
        )}
      </form>
    </DialogShell>
  );
}
