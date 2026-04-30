import providerCatalogJson from "../provider-catalog.json";

export * from "./config-refs";

export const APP_NAME = "Data Genie";

export const CONNECTOR_TYPE_IDS = ["jira", "google_drive", "sharepoint"] as const;
export type SharedConnectorTypeId = (typeof CONNECTOR_TYPE_IDS)[number];

export const MANAGED_CONNECTOR_TYPE_IDS = ["jira", "google_drive"] as const;
export type ManagedConnectorTypeId = (typeof MANAGED_CONNECTOR_TYPE_IDS)[number];

export const LLM_PROVIDER_IDS = ["openai", "anthropic", "openrouter", "gemini", "mistral", "preview"] as const;
export type SharedLlmProviderId = (typeof LLM_PROVIDER_IDS)[number];
export const MANAGED_LLM_PROVIDER_IDS = ["openai", "anthropic", "openrouter", "gemini", "mistral"] as const;
export type ManagedLlmProviderId = (typeof MANAGED_LLM_PROVIDER_IDS)[number];
export const EMBEDDING_PROVIDER_IDS = ["openai", "openrouter", "gemini", "mistral", "disabled"] as const;
export type EmbeddingProviderId = (typeof EMBEDDING_PROVIDER_IDS)[number];

export type ProviderCatalogEntry = {
  id: ManagedLlmProviderId;
  label: string;
  defaultBaseUrl: string;
  runtimeSupported: boolean;
  embeddingsSupported: boolean;
  envApiKeyNames: readonly string[];
  embeddingEnvApiKeyNames: readonly string[];
  llmModelSuggestions: ReadonlyArray<{ modelId: string; label: string }>;
  embeddingModelSuggestions: ReadonlyArray<{ modelId: string; label: string }>;
};

const providerCatalog = providerCatalogJson as ReadonlyArray<ProviderCatalogEntry>;

export const PROVIDER_CATALOG = providerCatalog;

export const SEARCH_LANGUAGE_IDS = ["en", "de", "fr", "es", "it", "nl", "hu"] as const;
export type SearchLanguageId = (typeof SEARCH_LANGUAGE_IDS)[number];

export const SEARCH_LANGUAGE_CATALOG = [
  { id: "en", label: { en: "English", de: "Englisch" } },
  { id: "de", label: { en: "German", de: "Deutsch" } },
  { id: "fr", label: { en: "French", de: "Franzosisch" } },
  { id: "es", label: { en: "Spanish", de: "Spanisch" } },
  { id: "it", label: { en: "Italian", de: "Italienisch" } },
  { id: "nl", label: { en: "Dutch", de: "Niederlandisch" } },
  { id: "hu", label: { en: "Hungarian", de: "Ungarisch" } },
] as const satisfies ReadonlyArray<{
  id: SearchLanguageId;
  label: Record<"en" | "de", string>;
}>;
