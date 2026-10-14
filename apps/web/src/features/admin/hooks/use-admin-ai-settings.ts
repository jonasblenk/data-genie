import { useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";

import {
  discoverLlmProviderModels,
  updateLlmProviderRegistry,
} from "@/lib/api";
import type { getDictionary } from "@/lib/i18n";
import type { FlashState } from "./use-admin-page-model";
import type { DiscoveredProviderModelsDialogState } from "../dialogs/admin-discovered-provider-models-dialog";
import {
  buildProviderRegistryDraft,
  getApiKeyValueForSave,
  getProviderRemainingModelCapacity,
  mergeDiscoveredProviderModels,
  splitDiscoveredProviderModels,
} from "../tabs/admin-ai-settings-utils";
import { buildEmptyLlmProviderRegistry } from "../utils/admin-defaults";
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
  },
  setFlash: (flash: FlashState | null) => void,
) {
  const [providerRegistryDraft, setProviderRegistryDraft] = useState(
    buildProviderRegistryDraft(buildEmptyLlmProviderRegistry()),
  );
  const [discoveredProviderModelsDialog, setDiscoveredProviderModelsDialog] =
    useState<DiscoveredProviderModelsDialogState | null>(null);

  useEffect(() => {
    setProviderRegistryDraft(
      buildProviderRegistryDraft(data.llmProviderRegistry),
    );
    setDiscoveredProviderModelsDialog(null);
  }, [data.llmProviderRegistry]);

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
        user_model_selection_enabled:
          providerRegistryDraft.user_model_selection_enabled,
        default_model_key: providerRegistryDraft.default_model_key,
      }),
  });
  const discoverProviderModelsMutation = useMutation({
    mutationFn: ({
      providerId,
      baseUrl,
      apiKey,
    }: {
      providerId: NonNullable<
        (typeof providerRegistryDraft.providers)[number]["provider_id"]
      >;
      baseUrl: string | null;
      apiKey: string | null;
    }) =>
      discoverLlmProviderModels({
        provider_id: providerId,
        base_url: baseUrl,
        api_key: apiKey,
      }),
  });

  async function handleSaveProviderRegistry(
    event: React.FormEvent<HTMLFormElement>,
  ) {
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

  async function handleDiscoverProviderModels(
    providerId: NonNullable<
      (typeof providerRegistryDraft.providers)[number]["provider_id"]
    >,
  ) {
    if (adminAccessRequired) {
      return;
    }

    const provider = providerRegistryDraft.providers.find(
      (entry) => entry.provider_id === providerId,
    );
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
      const { newModels, matchedCount } = splitDiscoveredProviderModels(
        providerRegistryDraft,
        providerId,
        result.models,
      );
      const remainingCapacity = getProviderRemainingModelCapacity(
        providerRegistryDraft,
        providerId,
      );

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

    const selectedModels = discoveredProviderModelsDialog.models.filter(
      (model) => selectedKeys.includes(model.key),
    );
    if (selectedModels.length === 0) {
      return;
    }

    setProviderRegistryDraft(
      (currentDraft) =>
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
    handleDiscoverProviderModels,
    handleImportDiscoveredProviderModels,
    handleSaveProviderRegistry,
    providerRegistryDraft,
    setDiscoveredProviderModelsDialog,
    setProviderRegistryDraft,
    state: {
      isSavingProviderRegistry: saveProviderRegistryMutation.isPending,
      discoveringProviderId: discoverProviderModelsMutation.isPending
        ? (discoverProviderModelsMutation.variables?.providerId ?? null)
        : null,
    },
  };
}
