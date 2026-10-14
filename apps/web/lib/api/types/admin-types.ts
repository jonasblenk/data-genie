import type { ManagedLlmProviderId } from "@data-genie/shared";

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

export type AdminDashboardData = {
  apiBaseUrl: string;
  apiOnline: boolean;
  authDenied: boolean;
  llmProviderRegistry: AdminLlmProviderRegistryRecord;
  users: AdminUserRecord[];
};
