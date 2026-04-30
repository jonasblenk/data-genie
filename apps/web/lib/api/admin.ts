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
  AdminDocumentPage,
  AdminEmbeddingSettingsRecord,
  AdminLlmProviderRecord,
  AdminLlmProviderRegistryRecord,
  AdminUserRecord,
  AdminUserRole,
  ConnectorPluginRecord,
  ConnectorDashboardData,
  ConnectorRecord,
  OperationsSummaryRecord,
  SyncJobRecord,
  WorkerDrainEventRecord,
} from "./types";

export const getLlmProviderRegistry = createJsonGet<AdminLlmProviderRegistryRecord>(
  "/api/admin/settings/llm-providers",
  "LLM provider registry is not available.",
);

export const updateLlmProviderRegistry = createJsonPut<AdminLlmProviderRegistryRecord>(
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

export const getEmbeddingSettings = createJsonGet<AdminEmbeddingSettingsRecord>(
  "/api/admin/settings/embeddings",
  "Embedding settings are not available.",
);

export const updateEmbeddingSettings = createJsonPut<AdminEmbeddingSettingsRecord>(
  "/api/admin/settings/embeddings",
  "Embedding settings could not be updated.",
);

export const listAdminUsers = createJsonGet<AdminUserRecord[]>("/api/admin/users", "Users are not available.");

export const createAdminUser = createJsonPost<AdminUserRecord>("/api/admin/users", "User could not be created.");

export const updateAdminUserRole = (input: { userId: string; role: AdminUserRole }) =>
  createJsonPatch<AdminUserRecord>(`/api/admin/users/${input.userId}`, "User role could not be updated.")({
    role: input.role,
  });

export async function deleteAdminUser(userId: string) {
  const response = await apiFetch(`/api/admin/users/${userId}`, {
    method: "DELETE",
    cache: "no-store",
  });
  await ensureOk(response, "User could not be deleted.");
}

export async function listAdminDocuments(input: {
  page: number;
  pageSize: number;
  connectorId?: string | null;
  search?: string | null;
  sortBy?: string | null;
  sortDir?: "asc" | "desc" | null;
}) {
  const params = new URLSearchParams();
  params.set("page", String(input.page));
  params.set("page_size", String(input.pageSize));
  if (input.connectorId) params.set("connector_id", input.connectorId);
  if (input.search) params.set("search", input.search);
  if (input.sortBy) params.set("sort_by", input.sortBy);
  if (input.sortDir) params.set("sort_dir", input.sortDir);
  return apiJsonFetch<AdminDocumentPage>(`/api/admin/documents?${params.toString()}`, {
    cache: "no-store",
  }, "Documents are not available.");
}

export async function getConnectorDashboardData() {
  const apiBaseUrl = getApiBaseUrl();

  try {
    const [
      connectorsResponse,
      catalogResponse,
      workerDrainsResponse,
      operationsSummaryResponse,
      llmProviderRegistryResponse,
      embeddingSettingsResponse,
      usersResponse,
    ] = await Promise.all([
      apiFetch("/api/connectors", { cache: "no-store" }),
      apiFetch("/api/connectors/plugins", { cache: "no-store" }),
      apiFetch("/api/connectors/worker-drains", { cache: "no-store" }),
      apiFetch("/api/connectors/operations/summary", { cache: "no-store" }),
      apiFetch("/api/admin/settings/llm-providers", { cache: "no-store" }),
      apiFetch("/api/admin/settings/embeddings", { cache: "no-store" }),
      apiFetch("/api/admin/users", { cache: "no-store" }),
    ]);

    if (
      connectorsResponse.status === 403 ||
      catalogResponse.status === 403 ||
      workerDrainsResponse.status === 403 ||
      operationsSummaryResponse.status === 403 ||
      llmProviderRegistryResponse.status === 403 ||
      embeddingSettingsResponse.status === 403 ||
      usersResponse.status === 403
    ) {
      return {
        apiBaseUrl,
        apiOnline: true,
        authDenied: true,
        plugins: [] as ConnectorPluginRecord[],
        connectors: [] as ConnectorRecord[],
        workerDrains: [] as WorkerDrainEventRecord[],
        operationsSummary: buildEmptyOperationsSummary(),
        queuedJobs: 0,
        llmProviderRegistry: buildEmptyLlmProviderRegistry(),
        embeddingSettings: buildEmptyEmbeddingSettings(),
        users: [],
      } satisfies ConnectorDashboardData;
    }

    if (
      !connectorsResponse.ok ||
      !catalogResponse.ok ||
      !workerDrainsResponse.ok ||
      !operationsSummaryResponse.ok ||
      !llmProviderRegistryResponse.ok ||
      !embeddingSettingsResponse.ok ||
      !usersResponse.ok
    ) {
      throw new Error("Connector API is not available.");
    }

    const plugins = await readJsonResponse<ConnectorPluginRecord[]>(catalogResponse);
    const connectors = await readJsonResponse<Omit<ConnectorRecord, "recent_sync_jobs">[]>(connectorsResponse);
    const workerDrains = await readJsonResponse<WorkerDrainEventRecord[]>(workerDrainsResponse);
    const operationsSummary = await readJsonResponse<OperationsSummaryRecord>(operationsSummaryResponse);
    const llmProviderRegistry = await readJsonResponse<AdminLlmProviderRegistryRecord>(llmProviderRegistryResponse);
    const embeddingSettings = await readJsonResponse<AdminEmbeddingSettingsRecord>(embeddingSettingsResponse);
    const users = await readJsonResponse<AdminUserRecord[]>(usersResponse);
    const jobsPerConnector = await Promise.all(
      connectors.map(async (connector) => {
        const response = await apiFetch(`/api/connectors/${connector.id}/jobs`, {
          cache: "no-store",
        });
        if (!response.ok) {
          return [] as SyncJobRecord[];
        }
        return readJsonResponse<SyncJobRecord[]>(response);
      }),
    );

    const queuedJobs = jobsPerConnector
      .flat()
      .filter((job) => job.status === "queued" || job.status === "running").length;

    const connectorsWithJobs: ConnectorRecord[] = connectors.map((connector, index) => ({
      ...connector,
      recent_sync_jobs: jobsPerConnector[index].slice(0, 3),
    }));

    return {
      apiBaseUrl,
      apiOnline: true,
      authDenied: false,
      plugins,
      connectors: connectorsWithJobs,
      workerDrains: workerDrains.slice(0, 6),
      operationsSummary,
      queuedJobs,
      llmProviderRegistry,
      embeddingSettings,
      users,
    } satisfies ConnectorDashboardData;
  } catch {
    return {
      apiBaseUrl,
      apiOnline: false,
      authDenied: false,
      plugins: [] as ConnectorPluginRecord[],
      connectors: [] as ConnectorRecord[],
      workerDrains: [] as WorkerDrainEventRecord[],
      operationsSummary: buildEmptyOperationsSummary(),
      queuedJobs: 0,
      llmProviderRegistry: buildEmptyLlmProviderRegistry(),
      embeddingSettings: buildEmptyEmbeddingSettings(),
      users: [],
    } satisfies ConnectorDashboardData;
  }
}

function buildEmptyOperationsSummary(): OperationsSummaryRecord {
  return {
    total_connectors: 0,
    healthy_connectors: 0,
    unhealthy_connectors: 0,
    connectors_with_backlog: 0,
    connectors_with_running_jobs: 0,
    connectors_with_consecutive_failures: 0,
    stalled_connectors: 0,
    connectors_with_acl_gaps: 0,
    connectors_with_scope_gaps: 0,
    connectors_with_fail_closed_removals: 0,
    recent_warning_drains: 0,
    recent_failed_drains: 0,
    most_recent_drain_at: null,
    attention_connectors: [],
  };
}

function buildEmptyLlmProviderRegistry(): AdminLlmProviderRegistryRecord {
  return {
    providers: PROVIDER_CATALOG.map((provider) => ({
      provider_id: provider.id,
      enabled: false,
      runtime_supported: provider.runtimeSupported,
      display_name: provider.label,
      base_url: null,
      api_key_reference: null,
      has_secret: false,
      masked_secret: null,
      allowed_models: [],
      updated_at: null,
    })),
    user_model_selection_enabled: false,
    default_model_key: null,
    available_search_languages: ["en", "de"],
    default_search_languages: ["en", "de"],
  };
}

function buildEmptyEmbeddingSettings(): AdminEmbeddingSettingsRecord {
  return {
    provider_id: "disabled",
    base_url: null,
    api_key_reference: null,
    has_secret: false,
    masked_secret: null,
    model_id: null,
    timeout_seconds: 30,
    updated_at: null,
    source: "defaults",
  };
}
