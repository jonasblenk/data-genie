import { PROVIDER_CATALOG } from "@data-genie/shared";
import type { AdminLlmProviderRegistryRecord } from "@/lib/api";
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
  };
}
