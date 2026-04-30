import { apiJsonFetch, createJsonGet, createJsonPost } from "./core";
import type { ConnectorPluginAuthStartRecord, UserPluginConnectionRecord } from "./types";

export const listAllUserPluginConnections = createJsonGet<UserPluginConnectionRecord[]>(
  "/api/user-settings/plugins",
  "User plugin settings are not available.",
);

export async function listUserPluginConnections(pluginId: string) {
  return apiJsonFetch<UserPluginConnectionRecord[]>(`/api/user-settings/plugins/${pluginId}`, {
    cache: "no-store",
  }, "User plugin settings are not available.");
}

export async function startUserPluginAuth(pluginId: string, connectorId: string, redirectUri: string) {
  return apiJsonFetch<ConnectorPluginAuthStartRecord>(`/api/user-settings/plugins/${pluginId}/connectors/${connectorId}/auth/start`, {
    method: "POST",
    cache: "no-store",
    body: { redirect_uri: redirectUri },
  }, "User plugin auth could not be started.");
}

export async function completeUserPluginAuth(
  pluginId: string,
  connectorId: string,
  payload: {
    code: string;
    state: string;
    redirectUri: string;
  },
) {
  return apiJsonFetch<UserPluginConnectionRecord>(`/api/user-settings/plugins/${pluginId}/connectors/${connectorId}/auth/exchange`, {
    method: "POST",
    cache: "no-store",
    body: {
      code: payload.code,
      state: payload.state,
      redirect_uri: payload.redirectUri,
    },
  }, "User plugin auth could not be completed.");
}

export const disconnectUserPluginAuth = (pluginId: string, connectorId: string) =>
  createJsonPost<UserPluginConnectionRecord>(
    `/api/user-settings/plugins/${pluginId}/connectors/${connectorId}/disconnect`,
    "User plugin auth could not be disconnected.",
  )();
