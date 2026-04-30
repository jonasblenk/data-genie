import type { EmbeddingProviderId, ManagedLlmProviderId } from "@data-genie/shared";

import type { SearchLanguage } from "./common-types";
import type { ConnectorPluginRecord, ConnectorRecord, WorkerDrainEventRecord } from "./connector-types";
import type { OperationsSummaryRecord } from "./retrieval-types";

export type AdminLlmAllowedModelRecord = {
  key: string;
  model_id: string;
  label: string;
  openrouter_provider_slug: string | null;
  enabled_for_users: boolean;
  is_default: boolean;
  origin: "catalog" | "custom";
};

export type AdminLlmProviderRecord = {
  provider_id: ManagedLlmProviderId;
  enabled: boolean;
  runtime_supported: boolean;
  display_name: string;
  base_url: string | null;
  api_key_reference: string | null;
  has_secret: boolean;
  masked_secret: string | null;
  allowed_models: AdminLlmAllowedModelRecord[];
  updated_at: string | null;
};

export type AdminLlmProviderRegistryRecord = {
  providers: AdminLlmProviderRecord[];
  user_model_selection_enabled: boolean;
  default_model_key: string | null;
  available_search_languages: SearchLanguage[];
  default_search_languages: SearchLanguage[];
};

export type AdminDiscoveredProviderModelRecord = {
  key: string;
  model_id: string;
  label: string;
  released_at: string | null;
  origin: "catalog" | "custom";
};

export type AdminDiscoveredProviderModelsRecord = {
  provider_id: ManagedLlmProviderId;
  models: AdminDiscoveredProviderModelRecord[];
};

export type AdminEmbeddingSettingsRecord = {
  provider_id: EmbeddingProviderId;
  base_url: string | null;
  api_key_reference: string | null;
  has_secret: boolean;
  masked_secret: string | null;
  model_id: string | null;
  timeout_seconds: number;
  updated_at: string | null;
  source: "database" | "environment" | "defaults" | string;
};

export type AdminUserRole = "admin" | "member";

export type AdminUserRecord = {
  id: string;
  email: string;
  display_name: string;
  profile_image_url: string | null;
  identity_provider: string;
  external_subject: string;
  is_active: boolean;
  is_admin: boolean;
  is_auditor: boolean;
  role: AdminUserRole;
  last_login_at: string | null;
  created_at: string;
  updated_at: string;
};

export type AdminDocumentRecord = {
  id: string;
  connector_id: string;
  connector_type: string;
  plugin_id: string | null;
  plugin_label: string | null;
  connector_name: string;
  external_id: string;
  title: string;
  source_url: string | null;
  mime_type: string | null;
  status: string;
  embedding_model: string | null;
  chunk_count: number;
  allowed_principal_ids: string[];
  metadata_json: Record<string, unknown>;
  last_indexed_at: string | null;
  source_updated_at: string | null;
  created_at: string;
};

export type AdminDocumentPage = {
  items: AdminDocumentRecord[];
  total: number;
  page: number;
  page_size: number;
};

export type ConnectorDashboardData = {
  apiBaseUrl: string;
  apiOnline: boolean;
  authDenied: boolean;
  plugins: ConnectorPluginRecord[];
  connectors: ConnectorRecord[];
  workerDrains: WorkerDrainEventRecord[];
  operationsSummary: OperationsSummaryRecord;
  queuedJobs: number;
  llmProviderRegistry: AdminLlmProviderRegistryRecord;
  embeddingSettings: AdminEmbeddingSettingsRecord;
  users: AdminUserRecord[];
};
