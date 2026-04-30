import { PROVIDER_CATALOG } from "@data-genie/shared";

import type {
  AdminEmbeddingSettingsRecord,
  AdminLlmProviderRegistryRecord,
  OperationsSummaryRecord,
} from "@/lib/api";

export function buildEmptyOperationsSummary(): OperationsSummaryRecord {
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

export function buildEmptyLlmProviderRegistry(): AdminLlmProviderRegistryRecord {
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

export function buildEmptyEmbeddingSettings(): AdminEmbeddingSettingsRecord {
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
