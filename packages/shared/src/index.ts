import providerCatalogJson from "../provider-catalog.json";

export * from "./config-refs";

export const APP_NAME = "Data Genie";

export const LLM_PROVIDER_IDS = ["openai", "anthropic", "openrouter", "gemini", "mistral", "preview"] as const;
export type SharedLlmProviderId = (typeof LLM_PROVIDER_IDS)[number];
export const MANAGED_LLM_PROVIDER_IDS = ["openai", "anthropic", "openrouter", "gemini", "mistral"] as const;
export type ManagedLlmProviderId = (typeof MANAGED_LLM_PROVIDER_IDS)[number];
export type ProviderCatalogEntry = {
  id: ManagedLlmProviderId;
  label: string;
  defaultBaseUrl: string;
  runtimeSupported: boolean;
  envApiKeyNames: readonly string[];
  llmModelSuggestions: ReadonlyArray<{ modelId: string; label: string }>;
};

const providerCatalog = providerCatalogJson as ReadonlyArray<ProviderCatalogEntry>;

export const PROVIDER_CATALOG = providerCatalog;
