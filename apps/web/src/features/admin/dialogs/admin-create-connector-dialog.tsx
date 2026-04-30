import { useEffect, useState } from "react";

import { InputField } from "@/components/input-field";
import { SettingsField } from "@/components/settings-field";
import { Button } from "@/components/ui/button";
import { DialogShell } from "@/components/ui/dialog";
import { useAdminPageContext } from "../admin-context";
import { EmptyStateCard, Toast } from "../admin-ui";
import { AppSelect } from "@/components/app-select";
import { getPluginExtraString } from "../connectors/plugin-i18n";
import {
  buildCredentialAuthKindOptions,
  getInitialCredentialAuthKind,
  renderConnectorFields,
} from "../connectors/connector-form";
import { DialogActions } from "./connector-dialog-sections";
import type { ConnectorPluginRecord } from "@/lib/api";

const DEFAULT_PLUGIN_AUTH_CARD_TITLE = "Connector authorization";
const DEFAULT_PLUGIN_AUTH_CARD_BODY =
  "Use the plugin authorization flow to connect this workspace-owned integration.";
const DEFAULT_PLUGIN_AUTH_ERROR_TITLE = "Connector authorization failed";

export function AdminCreateConnectorDialog({
  open,
  onClose,
  selectedPlugin,
  isCreating,
  pluginOptions,
  createSubmitAction,
  oauthErrorMessage,
  onPluginChange,
  onSubmit,
  onCancel,
}: {
  open: boolean;
  onClose: () => void;
  selectedPlugin: ConnectorPluginRecord | null;
  isCreating: boolean;
  pluginOptions: ReadonlyArray<{ value: string; label: string }>;
  createSubmitAction: "create" | "create-and-connect" | null;
  oauthErrorMessage: string | null;
  onPluginChange: (value: string) => void;
  onSubmit: (event: React.FormEvent<HTMLFormElement>) => void;
  onCancel: () => void;
}) {
  const { adminAccessRequired, dict } = useAdminPageContext();
  const [credentialValue, setCredentialValue] = useState("");
  const [authKind, setAuthKind] = useState(() => (selectedPlugin ? getInitialCredentialAuthKind(selectedPlugin) : ""));
  const oauthTitle =
    getPluginExtraString(selectedPlugin, ["admin", "auth", "card_title"]) ??
    DEFAULT_PLUGIN_AUTH_CARD_TITLE;
  const oauthBody =
    getPluginExtraString(selectedPlugin, ["admin", "auth", "card_body"]) ??
    DEFAULT_PLUGIN_AUTH_CARD_BODY;
  const oauthErrorTitle =
    getPluginExtraString(selectedPlugin, ["admin", "auth", "start_error_title"]) ??
    DEFAULT_PLUGIN_AUTH_ERROR_TITLE;

  useEffect(() => {
    setAuthKind(selectedPlugin ? getInitialCredentialAuthKind(selectedPlugin) : "");
  }, [selectedPlugin]);

  useEffect(() => {
    if (!open) {
      setCredentialValue("");
      setAuthKind(selectedPlugin ? getInitialCredentialAuthKind(selectedPlugin) : "");
    }
  }, [open, selectedPlugin]);

  return (
    <DialogShell
      open={open}
      onClose={onClose}
      title={dict.connectorsPage.createForm.title}
      description={dict.connectorsPage.createForm.description}
      wide
    >
      {adminAccessRequired ? (
        <EmptyStateCard body={dict.connectorsPage.adminOnlyBody} compact />
      ) : !selectedPlugin ? (
        <EmptyStateCard body={dict.connectorsPage.createForm.description} compact />
      ) : (
        <form className="grid min-w-0 gap-5" onSubmit={onSubmit}>
          {/* Identity */}
          <div className="grid min-w-0 gap-4 md:grid-cols-2">
            <AppSelect
              label={dict.connectorsPage.createForm.connectorType}
              name="pluginId"
              value={selectedPlugin.plugin_id}
              ariaLabel={dict.connectorsPage.createForm.connectorType}
              options={pluginOptions}
              onChange={(value) => onPluginChange(value)}
            />
            <InputField
              label={dict.connectorsPage.createForm.connectorName}
              name="connectorName"
              defaultValue=""
              required
              minLength={3}
              maxLength={255}
              disabled={isCreating}
              placeholder={dict.connectorsPage.createForm.connectorNamePlaceholder}
            />
          </div>

          {/* Configuration */}
          <div className="grid min-w-0 gap-4 md:grid-cols-2">
            {renderConnectorFields({
              plugin: selectedPlugin,
              disabled: isCreating,
              mode: "create",
            })}
          </div>

          {/* Credentials — OAuth plugins connect after create */}
          {selectedPlugin.auth.kind !== "oauth" ? (
            <div className="grid min-w-0 gap-4 md:grid-cols-2">
              <AppSelect
                label={dict.connectorsPage.createForm.authKind}
                name="authKind"
                value={authKind}
                ariaLabel={dict.connectorsPage.createForm.authKind}
                options={buildCredentialAuthKindOptions({ plugin: selectedPlugin, dictionary: dict })}
                onChange={(value) => setAuthKind(value as typeof authKind)}
                disabled={isCreating}
              />
              <SettingsField
                name="credentialValue"
                label={dict.connectorsPage.createForm.credentialValue}
                value={credentialValue}
                onChange={setCredentialValue}
                disabled={isCreating}
                secret
              />
            </div>
          ) : null}

          {selectedPlugin.auth.kind === "oauth" ? (
            <div className="space-y-3 rounded-xl border border-border/60 bg-background/50 p-4">
              <div>
                <p className="text-sm font-semibold text-foreground">{oauthTitle}</p>
                <p className="mt-1.5 text-sm leading-6 text-muted-foreground">{oauthBody}</p>
              </div>
              {oauthErrorMessage ? (
                <Toast
                  title={oauthErrorTitle}
                  body={oauthErrorMessage}
                  tone="error"
                />
              ) : null}
              <Button
                type="submit"
                name="submitAction"
                value="create-and-connect"
                variant="outline"
                disabled={isCreating}
              >
                {isCreating && createSubmitAction === "create-and-connect"
                  ? dict.connectorsPage.createForm.submitAndConnectBusy
                  : selectedPlugin.auth.connect_label ?? dict.connectorsPage.createForm.submitAndConnect}
              </Button>
            </div>
          ) : null}
          <DialogActions
            cancelLabel={dict.connectorsPage.actions.cancel}
            confirmLabel={dict.connectorsPage.createForm.submit}
            confirmBusyLabel={`${dict.connectorsPage.createForm.submit}...`}
            disabled={isCreating}
            onCancel={onCancel}
          />
        </form>
      )}
    </DialogShell>
  );
}
