import { useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { discoverLlmProviderModels, updateEmbeddingSettings, updateLlmProviderRegistry } from "@/lib/api";
import type { getDictionary } from "@/lib/i18n";
import type { FlashState } from "../connectors/connector-form";
import type { DiscoveredProviderModelsDialogState } from "../dialogs/admin-discovered-provider-models-dialog";
import {
  buildEmbeddingFormDraft,
  buildProviderRegistryDraft,
  getApiKeyValueForSave,
  getProviderRemainingModelCapacity,
  mergeDiscoveredProviderModels,
  splitDiscoveredProviderModels,
} from "../tabs/admin-ai-settings-utils";
import { buildEmptyEmbeddingSettings, buildEmptyLlmProviderRegistry } from "../utils/admin-defaults";
import type { ActionMessages } from "./use-admin-page-model";

export function useAdminAiSettings(
  dict: ReturnType<typeof getDictionary>,
  adminAccessRequired: boolean,
  runAdminAction: <T>(params: {
    action: () => Promise<T>;
    messages: ActionMessages;
    onSuccess?: (result: T) => void;
  }) => Promise<boolean>,
  data: {
    llmProviderRegistry: Parameters<typeof buildProviderRegistryDraft>[0];
    embeddingSettings: Parameters<typeof buildEmbeddingFormDraft>[0];
  },
  setFlash: (flash: FlashState | null) => void,
) {
  const [providerRegistryDraft, setProviderRegistryDraft] = useState(
    buildProviderRegistryDraft(buildEmptyLlmProviderRegistry()),
  );
  const [embeddingDraft, setEmbeddingDraft] = useState(buildEmbeddingFormDraft(buildEmptyEmbeddingSettings()));
  const [discoveredProviderModelsDialog, setDiscoveredProviderModelsDialog] =
    useState<DiscoveredProviderModelsDialogState | null>(null);

  useEffect(() => {
    setProviderRegistryDraft(buildProviderRegistryDraft(data.llmProviderRegistry));
    setEmbeddingDraft(buildEmbeddingFormDraft(data.embeddingSettings));
    setDiscoveredProviderModelsDialog(null);
  }, [data.embeddingSettings, data.llmProviderRegistry]);

  const saveProviderRegistryMutation = useMutation({
    mutationFn: () =>
      updateLlmProviderRegistry({
        providers: providerRegistryDraft.providers.map((provider) => ({
          provider_id: provider.provider_id,
          enabled: provider.enabled,
          base_url: provider.base_url,
          api_key: getApiKeyValueForSave(provider.api_key_value),
          allowed_models: provider.allowed_models.map((model) => ({
            key: model.key,
            model_id: model.model_id,
            label: model.label,
            openrouter_provider_slug: model.openrouter_provider_slug,
            enabled_for_users: model.enabled_for_users,
            origin: model.origin,
          })),
        })),
        user_model_selection_enabled: providerRegistryDraft.user_model_selection_enabled,
        default_model_key: providerRegistryDraft.default_model_key,
        available_search_languages: providerRegistryDraft.available_search_languages,
        default_search_languages: providerRegistryDraft.default_search_languages,
      }),
  });
  const saveEmbeddingMutation = useMutation({
    mutationFn: () =>
      updateEmbeddingSettings({
        provider_id: embeddingDraft.provider_id,
        base_url: embeddingDraft.base_url,
        api_key: getApiKeyValueForSave(embeddingDraft.api_key_value),
        model_id: embeddingDraft.model_id?.trim() || null,
        timeout_seconds: embeddingDraft.timeout_seconds,
      }),
  });
  const discoverProviderModelsMutation = useMutation({
    mutationFn: ({
      providerId,
      baseUrl,
      apiKey,
    }: {
      providerId: NonNullable<(typeof providerRegistryDraft.providers)[number]["provider_id"]>;
      baseUrl: string | null;
      apiKey: string | null;
    }) =>
      discoverLlmProviderModels({
        provider_id: providerId,
        base_url: baseUrl,
        api_key: apiKey,
      }),
  });

  async function handleSaveProviderRegistry(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await runAdminAction({
      action: () => saveProviderRegistryMutation.mutateAsync(),
      messages: {
        successTitle: dict.connectorsPage.flash.llmUpdatedTitle,
        successBody: dict.connectorsPage.flash.llmUpdatedBody,
        errorTitle: dict.connectorsPage.flash.llmUpdateErrorTitle,
        errorBody: dict.connectorsPage.flash.llmUpdateErrorBody,
      },
    });
  }

  async function handleSaveEmbeddingSettings(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await runAdminAction({
      action: () => saveEmbeddingMutation.mutateAsync(),
      messages: {
        successTitle: dict.connectorsPage.flash.llmUpdatedTitle,
        successBody: dict.connectorsPage.flash.llmUpdatedBody,
        errorTitle: dict.connectorsPage.flash.llmUpdateErrorTitle,
        errorBody: dict.connectorsPage.flash.llmUpdateErrorBody,
      },
    });
  }

  async function handleDiscoverProviderModels(
    providerId: NonNullable<(typeof providerRegistryDraft.providers)[number]["provider_id"]>,
  ) {
    if (adminAccessRequired) {
      return;
    }

    const provider = providerRegistryDraft.providers.find((entry) => entry.provider_id === providerId);
    if (!provider) {
      return;
    }

    setFlash(null);

    try {
      const result = await discoverProviderModelsMutation.mutateAsync({
        providerId,
        baseUrl: provider.base_url,
        apiKey: getApiKeyValueForSave(provider.api_key_value),
      });
      const { newModels, matchedCount } = splitDiscoveredProviderModels(providerRegistryDraft, providerId, result.models);
      const remainingCapacity = getProviderRemainingModelCapacity(providerRegistryDraft, providerId);

      if (remainingCapacity === 0) {
        setFlash({
          title: dict.connectorsPage.flash.providerModelsCapacityReachedTitle,
          body: dict.connectorsPage.flash.providerModelsCapacityReachedBody,
          tone: "error",
        });
        return;
      }

      if (newModels.length === 0) {
        setFlash({
          title: dict.connectorsPage.flash.providerModelsNoNewTitle,
          body: dict.connectorsPage.flash.providerModelsNoNewBody
            .replace("{provider}", provider.display_name)
            .replace("{matched}", String(matchedCount)),
          tone: "success",
        });
        return;
      }

      setDiscoveredProviderModelsDialog({
        matchedCount,
        models: newModels,
        providerId,
        providerLabel: provider.display_name,
        remainingCapacity,
      });
    } catch (error) {
      setFlash({
        title: dict.connectorsPage.flash.providerModelsDiscoverErrorTitle,
        body:
          error instanceof Error && error.message.trim().length > 0
            ? error.message
            : dict.connectorsPage.flash.providerModelsDiscoverErrorBody,
        tone: "error",
      });
    }
  }

  function handleImportDiscoveredProviderModels(selectedKeys: string[]) {
    if (discoveredProviderModelsDialog === null) {
      return;
    }

    const selectedModels = discoveredProviderModelsDialog.models.filter((model) =>
      selectedKeys.includes(model.key),
    );
    if (selectedModels.length === 0) {
      return;
    }

    setProviderRegistryDraft((currentDraft) =>
      mergeDiscoveredProviderModels(
        currentDraft,
        discoveredProviderModelsDialog.providerId as NonNullable<
          (typeof currentDraft.providers)[number]["provider_id"]
        >,
        selectedModels,
      ).draft,
    );
    setDiscoveredProviderModelsDialog(null);
    setFlash({
      title: dict.connectorsPage.flash.providerModelsImportedTitle,
      body: dict.connectorsPage.flash.providerModelsImportedBody
        .replace("{provider}", discoveredProviderModelsDialog.providerLabel)
        .replace("{count}", String(selectedModels.length)),
      tone: "success",
    });
  }

  return {
    discoveredProviderModelsDialog,
    embeddingDraft,
    handleDiscoverProviderModels,
    handleImportDiscoveredProviderModels,
    handleSaveEmbeddingSettings,
    handleSaveProviderRegistry,
    providerRegistryDraft,
    setDiscoveredProviderModelsDialog,
    setEmbeddingDraft,
    setProviderRegistryDraft,
    state: {
      isSavingEmbedding: saveEmbeddingMutation.isPending,
      isSavingProviderRegistry: saveProviderRegistryMutation.isPending,
      discoveringProviderId: discoverProviderModelsMutation.isPending
        ? discoverProviderModelsMutation.variables?.providerId ?? null
        : null,
    },
  };
}
