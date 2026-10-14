import { PROVIDER_CATALOG } from "@data-genie/shared";

import {
  apiFetch,
  apiJsonFetch,
  createJsonGet,
  createJsonPatch,
  createJsonPost,
  createJsonPut,
  ensureOk,
  getApiBaseUrl,
  readJsonResponse,
} from "./core";
import type {
  AdminDiscoveredProviderModelsRecord,
  AdminLlmProviderRecord,
  AdminLlmProviderRegistryRecord,
  AdminUserRecord,
  AdminUserRole,
} from "./types";

export const getLlmProviderRegistry =
  createJsonGet<AdminLlmProviderRegistryRecord>(
    "/api/admin/settings/llm-providers",
    "LLM provider registry is not available.",
  );

export const updateLlmProviderRegistry =
  createJsonPut<AdminLlmProviderRegistryRecord>(
    "/api/admin/settings/llm-providers",
    "LLM provider registry could not be updated.",
  );

export async function discoverLlmProviderModels(input: {
  provider_id: AdminLlmProviderRecord["provider_id"];
  base_url?: string | null;
  api_key?: string | null;
}) {
  return apiJsonFetch<AdminDiscoveredProviderModelsRecord>(
    `/api/admin/settings/llm-providers/${input.provider_id}/discover-models`,
    {
      method: "POST",
      cache: "no-store",
      body: {
        base_url: input.base_url ?? null,
        api_key: input.api_key ?? null,
      },
    },
    "Provider model discovery is not available.",
  );
}

export const listAdminUsers = createJsonGet<AdminUserRecord[]>(
  "/api/admin/users",
  "Users are not available.",
);

export const createAdminUser = createJsonPost<AdminUserRecord>(
  "/api/admin/users",
  "User could not be created.",
);

export const updateAdminUserRole = (input: {
  userId: string;
  role: AdminUserRole;
}) =>
  createJsonPatch<AdminUserRecord>(
    `/api/admin/users/${input.userId}`,
    "User role could not be updated.",
  )({
    role: input.role,
  });

export async function deleteAdminUser(userId: string) {
  const response = await apiFetch(`/api/admin/users/${userId}`, {
    method: "DELETE",
    cache: "no-store",
  });
  await ensureOk(response, "User could not be deleted.");
}

export async function getAdminDashboardData() {
  const apiBaseUrl = getApiBaseUrl();
  try {
    const responses = await Promise.all([
      apiFetch("/api/admin/settings/llm-providers", { cache: "no-store" }),
      apiFetch("/api/admin/users", { cache: "no-store" }),
    ]);
    const authDenied = responses.some(
      (response) => response.status === 401 || response.status === 403,
    );
    if (responses.some((response) => !response.ok))
      return {
        apiBaseUrl,
        apiOnline: true,
        authDenied,
        llmProviderRegistry: emptyRegistry(),
        users: [],
      };
    return {
      apiBaseUrl,
      apiOnline: true,
      authDenied: false,
      llmProviderRegistry:
        (await responses[0]!.json()) as AdminLlmProviderRegistryRecord,
      users: (await responses[1]!.json()) as AdminUserRecord[],
    };
  } catch {
    return {
      apiBaseUrl,
      apiOnline: false,
      authDenied: false,
      llmProviderRegistry: emptyRegistry(),
      users: [],
    };
  }
}
function emptyRegistry(): AdminLlmProviderRegistryRecord {
  return {
    providers: [],
    user_model_selection_enabled: false,
    default_model_key: null,
  };
}
