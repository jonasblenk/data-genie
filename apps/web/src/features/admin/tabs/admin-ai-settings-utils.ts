import { PROVIDER_CATALOG, toEnvReference } from "@data-genie/shared";

import type {
  AdminDiscoveredProviderModelRecord,
  AdminEmbeddingSettingsRecord,
  AdminLlmAllowedModelRecord,
  AdminLlmProviderRecord,
  AdminLlmProviderRegistryRecord,
} from "@/lib/api";
import type { Dictionary, Locale } from "@/lib/i18n";

export type EditableProviderModelDraft = AdminLlmAllowedModelRecord;
export type EditableProviderDraft = AdminLlmProviderRecord & {
  api_key_value: string;
};
export type EditableProviderRegistryDraft = Omit<AdminLlmProviderRegistryRecord, "providers"> & {
  providers: EditableProviderDraft[];
};
export type EmbeddingFormDraft = AdminEmbeddingSettingsRecord & {
  api_key_value: string;
};

export type ProviderAccordionSummary = {
  baseUrlState: string;
  secretSource: string;
  modelCount: string;
  defaultModel: string;
};

export const MAX_PROVIDER_ALLOWED_MODELS = 32;

export type MergeDiscoveredProviderModelsResult = {
  draft: EditableProviderRegistryDraft;
  addedCount: number;
  matchedCount: number;
};

export type SplitDiscoveredProviderModelsResult = {
  newModels: AdminDiscoveredProviderModelRecord[];
  matchedCount: number;
};

export function updateProviderField<K extends keyof EditableProviderDraft>(
  draft: EditableProviderRegistryDraft,
  providerId: EditableProviderDraft["provider_id"],
  field: K,
  value: EditableProviderDraft[K],
): EditableProviderRegistryDraft {
  return {
    ...draft,
    providers: draft.providers.map((provider) =>
      provider.provider_id === providerId ? { ...provider, [field]: value } : provider,
    ),
  };
}

export function updateProviderModelField<K extends keyof EditableProviderModelDraft>(
  draft: EditableProviderRegistryDraft,
  providerId: EditableProviderDraft["provider_id"],
  modelIndex: number,
  field: K,
  value: EditableProviderModelDraft[K],
): EditableProviderRegistryDraft {
  let nextDefaultModelKey = draft.default_model_key;
  const providers = draft.providers.map((provider) => {
    if (provider.provider_id !== providerId) {
      return provider;
    }

    const previousModel = provider.allowed_models[modelIndex];
    const allowedModels = provider.allowed_models.map((model, index) =>
      index === modelIndex ? { ...model, [field]: value } : model,
    );

    if (field === "key" && previousModel?.is_default) {
      nextDefaultModelKey = String(value);
    }

    return {
      ...provider,
      allowed_models: allowedModels,
    };
  });

  return syncDefaultModelState({
    ...draft,
    default_model_key: nextDefaultModelKey,
    providers,
  });
}

export function addProviderModel(
  draft: EditableProviderRegistryDraft,
  providerId: EditableProviderDraft["provider_id"],
): EditableProviderRegistryDraft {
  return {
    ...draft,
    providers: draft.providers.map((provider) =>
      provider.provider_id === providerId
        ? {
            ...provider,
            allowed_models: [
              ...provider.allowed_models,
              {
                key: `${providerId}:custom-${provider.allowed_models.length + 1}`,
                model_id: "",
                label: "",
                openrouter_provider_slug: null,
                enabled_for_users: false,
                is_default: false,
                origin: "custom",
              },
            ],
          }
        : provider,
    ),
  };
}

export function mergeDiscoveredProviderModels(
  draft: EditableProviderRegistryDraft,
  providerId: EditableProviderDraft["provider_id"],
  discoveredModels: AdminDiscoveredProviderModelRecord[],
): MergeDiscoveredProviderModelsResult {
  const { newModels, matchedCount } = splitDiscoveredProviderModels(
    draft,
    providerId,
    discoveredModels,
  );
  const providers = draft.providers.map((provider) =>
    provider.provider_id === providerId
      ? {
          ...provider,
          allowed_models: [
            ...provider.allowed_models,
            ...newModels.map((discoveredModel) => ({
              key: discoveredModel.key,
              model_id: discoveredModel.model_id,
              label: discoveredModel.label,
              openrouter_provider_slug: null,
              enabled_for_users: false,
              is_default: false,
              origin: discoveredModel.origin,
            })),
          ],
        }
      : provider,
  );

  return {
    draft: syncDefaultModelState({
      ...draft,
      providers,
    }),
    addedCount: newModels.length,
    matchedCount,
  };
}

export function splitDiscoveredProviderModels(
  draft: EditableProviderRegistryDraft,
  providerId: EditableProviderDraft["provider_id"],
  discoveredModels: AdminDiscoveredProviderModelRecord[],
): SplitDiscoveredProviderModelsResult {
  const provider = draft.providers.find((entry) => entry.provider_id === providerId);
  if (!provider) {
    return { newModels: [], matchedCount: 0 };
  }

  const existingKeys = new Set(provider.allowed_models.map((model) => model.key));
  const existingModelIds = new Set(provider.allowed_models.map((model) => model.model_id));
  const newModels: AdminDiscoveredProviderModelRecord[] = [];
  let matchedCount = 0;

  for (const discoveredModel of discoveredModels) {
    if (
      existingKeys.has(discoveredModel.key) ||
      existingModelIds.has(discoveredModel.model_id)
    ) {
      matchedCount += 1;
      continue;
    }
    newModels.push(discoveredModel);
  }

  return { newModels, matchedCount };
}

export function getProviderRemainingModelCapacity(
  draft: EditableProviderRegistryDraft,
  providerId: EditableProviderDraft["provider_id"],
): number {
  const provider = draft.providers.find((entry) => entry.provider_id === providerId);
  if (!provider) {
    return MAX_PROVIDER_ALLOWED_MODELS;
  }
  return Math.max(MAX_PROVIDER_ALLOWED_MODELS - provider.allowed_models.length, 0);
}

export function removeProviderModel(
  draft: EditableProviderRegistryDraft,
  providerId: EditableProviderDraft["provider_id"],
  modelIndex: number,
): EditableProviderRegistryDraft {
  let removedDefaultKey: string | null = null;
  const providers = draft.providers.map((provider) => {
    if (provider.provider_id !== providerId) {
      return provider;
    }

    const removedModel = provider.allowed_models[modelIndex];
    if (removedModel?.is_default) {
      removedDefaultKey = removedModel.key;
    }

    return {
      ...provider,
      allowed_models: provider.allowed_models.filter((_, index) => index !== modelIndex),
    };
  });

  return syncDefaultModelState({
    ...draft,
    default_model_key:
      removedDefaultKey !== null && draft.default_model_key === removedDefaultKey
        ? null
        : draft.default_model_key,
    providers,
  });
}

export function setDefaultProviderModel(
  draft: EditableProviderRegistryDraft,
  modelKey: string | null,
): EditableProviderRegistryDraft {
  return syncDefaultModelState({
    ...draft,
    default_model_key: modelKey,
  });
}

export function syncDefaultModelState(
  draft: EditableProviderRegistryDraft,
): EditableProviderRegistryDraft {
  const validDefaultKey =
    draft.default_model_key &&
    draft.providers.some((provider) =>
      provider.allowed_models.some((model) => model.key === draft.default_model_key),
    )
      ? draft.default_model_key
      : null;

  return {
    ...draft,
    default_model_key: validDefaultKey,
    providers: draft.providers.map((provider) => ({
      ...provider,
      allowed_models: provider.allowed_models.map((model) => ({
        ...model,
        is_default: validDefaultKey !== null && model.key === validDefaultKey,
      })),
    })),
  };
}

export function getProviderRegistrySelectionOptions(dict: Dictionary) {
  return [
    { value: "disabled", label: dict.connectorsPage.aiAdmin.userModelSelectionDisabled },
    { value: "enabled", label: dict.connectorsPage.aiAdmin.userModelSelectionEnabled },
  ];
}

export function getEmbeddingProviderOptions(dict: Dictionary) {
  return [
    { value: "disabled", label: dict.connectorsPage.aiAdmin.embeddingDisabled },
    ...PROVIDER_CATALOG
      .filter((provider) => provider.id !== "anthropic")
      .map((provider) => {
        const id = provider.id as keyof typeof dict.providers;
        return {
          value: provider.id,
          label: provider.embeddingsSupported
            ? dict.providers[id]
            : `${dict.providers[id]} (${dict.connectorsPage.aiAdmin.savedForLater})`,
        };
      }),
  ];
}

export function getDefaultModelOptions(
  draft: EditableProviderRegistryDraft,
): Array<{ value: string; label: string }> {
  return draft.providers
    .filter((provider) => provider.enabled)
    .flatMap((provider) =>
      provider.allowed_models.map((model) => ({
        value: model.key,
        label: `${provider.display_name} · ${model.label || model.model_id || model.key}`,
      })),
    );
}

export function getProviderInitialAccordionValue(
  _draft: EditableProviderRegistryDraft,
): string {
  return "";
}

export function buildProviderRegistryDraft(
  record: AdminLlmProviderRegistryRecord,
): EditableProviderRegistryDraft {
  return {
    ...record,
    providers: record.providers.map((provider) => ({
      ...provider,
      api_key_value: provider.api_key_reference ?? "",
    })),
  };
}

export function getApiKeyValueForSave(apiKeyValue: string): string | null {
  const trimmed = apiKeyValue.trim();
  if (!trimmed) return null;
  if (trimmed.toLowerCase().startsWith("env:")) {
    const varName = trimmed.slice(4).trim();
    return varName ? toEnvReference(varName) : null;
  }
  return trimmed;
}

export function buildEmbeddingFormDraft(record: AdminEmbeddingSettingsRecord): EmbeddingFormDraft {
  return {
    ...record,
    api_key_value: record.api_key_reference ?? "",
  };
}

export function getEmbeddingProviderLabel(
  providerId: EmbeddingFormDraft["provider_id"],
  dict: Dictionary,
): string {
  if (providerId === "disabled") {
    return dict.connectorsPage.aiAdmin.embeddingDisabled;
  }
  const localizedLabel = dict.providers[providerId as keyof typeof dict.providers];
  if (typeof localizedLabel === "string" && localizedLabel.length > 0) {
    return localizedLabel;
  }
  return PROVIDER_CATALOG.find((provider) => provider.id === providerId)?.label ?? providerId;
}

export function getSearchLanguageSummary(
  values: string[],
  locale: Locale,
  getLabel: (value: string, localeKey: "en" | "de") => string,
  emptyLabel: string,
): string {
  if (values.length === 0) {
    return emptyLabel;
  }
  const localeKey = locale === "de" ? "de" : "en";
  return values.map((value) => getLabel(value, localeKey)).join(", ");
}
