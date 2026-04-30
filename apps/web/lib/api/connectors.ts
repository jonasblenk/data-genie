import { isEnvReference } from "@data-genie/shared";

import { apiJsonFetch, createJsonPost } from "./core";
import type {
  ConnectorCredentialAuthKind,
  GoogleDriveFolderRecord,
  ConnectorRecord,
  ConnectorPluginRecord,
  ConnectorType,
  ConnectorPluginAuthStartRecord,
  GoogleDriveFolderMutationRecord,
  SyncJobRecord,
  WorkerDrainTriggerRecord,
} from "./types";

export async function startConnectorPluginAuth(connectorId: string, pluginId: string, redirectUri: string) {
  return apiJsonFetch<ConnectorPluginAuthStartRecord>(`/api/connectors/${connectorId}/plugins/${pluginId}/auth/start`, {
    method: "POST",
    cache: "no-store",
    body: { redirect_uri: redirectUri },
  }, "Connector auth could not be started.");
}

async function listConnectorPluginResource<T>(connectorId: string, pluginId: string, resourceKey: string) {
  return apiJsonFetch<T>(`/api/connectors/${connectorId}/plugins/${pluginId}/resources/${resourceKey}`, {
    cache: "no-store",
  }, "Connector plugin resource could not be loaded.");
}

async function runConnectorPluginAction<T>(
  connectorId: string,
  pluginId: string,
  actionKey: string,
  payload: Record<string, unknown>,
) {
  return apiJsonFetch<T>(`/api/connectors/${connectorId}/plugins/${pluginId}/actions/${actionKey}`, {
    method: "POST",
    cache: "no-store",
    body: { payload },
  }, "Connector plugin action could not be completed.");
}

export async function completeConnectorPluginAuth(
  connectorId: string,
  pluginId: string,
  payload: {
    code: string;
    state: string;
    redirectUri: string;
  },
) {
  return apiJsonFetch<ConnectorRecord>(`/api/connectors/${connectorId}/plugins/${pluginId}/auth/exchange`, {
    method: "POST",
    cache: "no-store",
    body: {
      code: payload.code,
      state: payload.state,
      redirect_uri: payload.redirectUri,
    },
  }, "Connector auth could not be completed.");
}

export async function triggerConnectorSync(connectorId: string, options?: { fullSync?: boolean }) {
  return apiJsonFetch<SyncJobRecord>(`/api/connectors/${connectorId}/sync`, {
    method: "POST",
    cache: "no-store",
    body: { cursor_token: null, full_sync: options?.fullSync === true },
  }, "Connector sync could not be queued.");
}

export const cancelConnectorSyncJob = (connectorId: string, jobId: string) =>
  createJsonPost<SyncJobRecord>(`/api/connectors/${connectorId}/jobs/${jobId}/cancel`, "Connector sync could not be stopped.")();

export const triggerWorkerDrain = (maxRuns: number) =>
  createJsonPost<WorkerDrainTriggerRecord>("/api/connectors/operations/drain", "Worker drain could not be triggered.")({
    max_runs: maxRuns,
  });

export async function createConnector(input: {
  pluginId: string | ConnectorPluginRecord["plugin_id"];
  name: string;
  configJson: Record<string, unknown>;
  credential?: {
    authKind: ConnectorCredentialAuthKind;
    credentialValue: string;
  };
}) {
  const credentialPayload = input.credential
    ? {
        auth_kind: input.credential.authKind,
        ...(isEnvReference(input.credential.credentialValue)
          ? { env_ref: input.credential.credentialValue }
          : { value: input.credential.credentialValue }),
      }
    : null;

  return apiJsonFetch<Omit<ConnectorRecord, "recent_sync_jobs">>("/api/connectors", {
    method: "POST",
    cache: "no-store",
    body: {
      plugin_id: input.pluginId,
      name: input.name,
      config_json: input.configJson,
      credential: credentialPayload,
    },
  }, "Connector could not be created.");
}

export async function updateConnector(input: {
  connectorId: string;
  name?: string;
  configJson?: Record<string, unknown>;
  credential?: {
    authKind: ConnectorCredentialAuthKind;
    credentialValue: string;
  };
}) {
  const credentialPayload = input.credential
    ? {
        auth_kind: input.credential.authKind,
        ...(isEnvReference(input.credential.credentialValue)
          ? { env_ref: input.credential.credentialValue }
          : { value: input.credential.credentialValue }),
      }
    : null;

  return apiJsonFetch<Omit<ConnectorRecord, "recent_sync_jobs">>(`/api/connectors/${input.connectorId}`, {
    method: "PATCH",
    cache: "no-store",
    body: {
      name: input.name,
      config_json: input.configJson,
      credential: credentialPayload,
    },
  }, "Connector could not be updated.");
}

export async function addGoogleDriveFolder(connectorId: string, pluginId: string, folderId: string) {
  return runConnectorPluginAction<GoogleDriveFolderMutationRecord>(
    connectorId,
    pluginId,
    "add-folder",
    { folder_id: folderId },
  );
}

export async function listGoogleDriveFolders(connectorId: string, pluginId: string) {
  return listConnectorPluginResource<GoogleDriveFolderRecord[]>(connectorId, pluginId, "folders");
}

export async function syncGoogleDriveFolder(connectorId: string, pluginId: string, folderId: string) {
  return runConnectorPluginAction<SyncJobRecord>(
    connectorId,
    pluginId,
    "sync-folder",
    { folder_id: folderId },
  );
}

export async function removeGoogleDriveFolder(connectorId: string, pluginId: string, folderId: string) {
  return runConnectorPluginAction<GoogleDriveFolderMutationRecord>(
    connectorId,
    pluginId,
    "remove-folder",
    { folder_id: folderId },
  );
}
