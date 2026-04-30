import { describe, expect, it } from "vitest";

import type { ConnectorPluginRecord } from "@/lib/api";
import {
  buildConnectorConfigFromForm,
  getInitialCredentialAuthKind,
  getSupportedCredentialAuthKinds,
  hasValidCredentialInput,
} from "./connector-form";

const jiraPlugin: ConnectorPluginRecord = {
  plugin_id: "jira",
  connector_type: "jira",
  label: "Jira",
  supports_rag: true,
  supports_mcp_actions: true,
  status: "first-wave",
  supported_auth_kinds: ["oauth", "oauth_refresh_token"],
  config_fields: [
    {
      key: "base_url",
      input_name: "baseUrl",
      label: "Base URL",
      input_type: "text",
      placeholder: null,
      help_text: null,
      required: true,
      required_group: null,
      show_in_create: true,
      show_in_edit: true,
    },
    {
      key: "project_keys",
      input_name: "projectKeys",
      label: "Project keys",
      input_type: "string_list",
      placeholder: null,
      help_text: null,
      required: true,
      required_group: null,
      show_in_create: true,
      show_in_edit: true,
    },
  ],
  auth: {
    kind: "oauth",
    connect_label: "Connect Jira",
    reconnect_label: "Reconnect Jira",
    connect_after_create: true,
  },
  actions: [],
  resources: [],
  extra: {},
};

const googleDrivePlugin: ConnectorPluginRecord = {
  plugin_id: "google_drive",
  connector_type: "google_drive",
  label: "Google Drive",
  supports_rag: true,
  supports_mcp_actions: false,
  status: "first-wave",
  supported_auth_kinds: ["service_account"],
  config_fields: [
    {
      key: "drive_id",
      input_name: "driveId",
      label: "Shared drive ID",
      input_type: "text",
      placeholder: null,
      help_text: null,
      required: false,
      required_group: "drive_scope",
      show_in_create: true,
      show_in_edit: true,
    },
    {
      key: "delegated_user_email",
      input_name: "delegatedUserEmail",
      label: "Delegated user email",
      input_type: "text",
      placeholder: null,
      help_text: null,
      required: true,
      required_group: null,
      show_in_create: true,
      show_in_edit: true,
    },
    {
      key: "folder_ids",
      input_name: "folderIds",
      label: "Folder IDs",
      input_type: "string_list",
      placeholder: null,
      help_text: null,
      required: false,
      required_group: "drive_scope",
      show_in_create: true,
      show_in_edit: false,
    },
  ],
  auth: {
    kind: "credential",
    connect_label: null,
    reconnect_label: null,
    connect_after_create: false,
  },
  actions: [],
  resources: [],
  extra: {},
};

describe("buildConnectorConfigFromForm", () => {
  it("keeps existing Google Drive folder ids when the edit dialog hides the folder input", () => {
    const formData = new FormData();
    formData.set("driveId", "");
    formData.set("delegatedUserEmail", "office@example.com");

    const result = buildConnectorConfigFromForm({
      plugin: googleDrivePlugin,
      formData,
      existingConfig: {
        folder_ids: ["folder-123", "folder-456"],
      },
      validationTitle: "Connector details missing",
    });

    expect(result).toEqual({
      ok: true,
      value: {
        drive_id: "",
        delegated_user_email: "office@example.com",
        folder_ids: ["folder-123", "folder-456"],
      },
    });
  });

  it("requires delegated user email for Google Drive config", () => {
    const formData = new FormData();
    formData.set("driveId", "drive-123");

    const result = buildConnectorConfigFromForm({
      plugin: googleDrivePlugin,
      formData,
      validationTitle: "Connector details missing",
    });

    expect(result).toEqual({
      ok: false,
      flash: {
        title: "Connector details missing",
        body: 'Google Drive requires "Delegated user email".',
        tone: "error",
      },
    });
  });

  it("preserves env references for Jira list config fields", () => {
    const formData = new FormData();
    formData.set("baseUrl", "env:JIRA_BASE_URL");
    formData.set("projectKeys", "env:JIRA_PROJECT_KEYS");

    const result = buildConnectorConfigFromForm({
      plugin: jiraPlugin,
      formData,
      validationTitle: "Connector details missing",
    });

    expect(result).toEqual({
      ok: true,
      value: {
        base_url: "env:JIRA_BASE_URL",
        project_keys: "env:JIRA_PROJECT_KEYS",
      },
    });
  });

  it("preserves env references for Google Drive folder ids", () => {
    const formData = new FormData();
    formData.set("driveId", "");
    formData.set("delegatedUserEmail", "env:GOOGLE_DRIVE_USER");
    formData.set("folderIds", "env:GOOGLE_DRIVE_FOLDER_IDS");

    const result = buildConnectorConfigFromForm({
      plugin: googleDrivePlugin,
      formData,
      validationTitle: "Connector details missing",
    });

    expect(result).toEqual({
      ok: true,
      value: {
        drive_id: "",
        delegated_user_email: "env:GOOGLE_DRIVE_USER",
        folder_ids: "env:GOOGLE_DRIVE_FOLDER_IDS",
      },
    });
  });

  it("only offers service-account auth for Google Drive", () => {
    expect(getSupportedCredentialAuthKinds(googleDrivePlugin)).toEqual(["service_account"]);
    expect(getInitialCredentialAuthKind(googleDrivePlugin)).toBe("service_account");
    expect(hasValidCredentialInput("service_account", "env:DRIVE_SA_JSON", googleDrivePlugin)).toBe(true);
    expect(hasValidCredentialInput("", "env:DRIVE_SA_JSON", googleDrivePlugin)).toBe(false);
    expect(hasValidCredentialInput("oauth_refresh_token", "token", googleDrivePlugin)).toBe(false);
  });
});
