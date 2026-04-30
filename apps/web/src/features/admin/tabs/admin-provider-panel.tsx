import { ExternalLink, Eye, Star } from "lucide-react";

import { Button } from "@/components/ui/button";

import { SettingsField } from "@/components/settings-field";
import { useAdminPageContext } from "../admin-context";
import type { EditableProviderDraft, EditableProviderRegistryDraft } from "./admin-ai-settings-utils";
import {
  addProviderModel,
  removeProviderModel,
  setDefaultProviderModel,
  updateProviderField,
  updateProviderModelField,
} from "./admin-ai-settings-utils";
import { AdminProviderModelCard } from "./admin-provider-model-card";

export function AdminProviderPanel({
  provider,
  draft,
  disabled,
  discovering,
  onDiscover,
  onDraftChange,
}: {
  provider: EditableProviderDraft;
  draft: EditableProviderRegistryDraft;
  disabled: boolean;
  discovering: boolean;
  onDiscover: () => void;
  onDraftChange: (next: EditableProviderRegistryDraft) => void;
}) {
  const { dict } = useAdminPageContext();
  const canDiscoverModels = provider.has_secret || provider.api_key_value.trim().length > 0;
  const showOpenRouterProviderColumn = provider.provider_id === "openrouter";

  return (
    <div className="grid gap-5 border-t border-border/60 px-4 py-4 sm:px-5">
      <section className="grid gap-4">
        <p className="text-sm font-semibold text-foreground">{dict.connectorsPage.aiAdmin.connectionSettings}</p>

        <div className="grid gap-4 md:grid-cols-2">
          <SettingsField
            label={dict.connectorsPage.aiAdmin.baseUrl}
            value={provider.base_url ?? ""}
            disabled={disabled}
            onChange={(value) =>
              onDraftChange(updateProviderField(draft, provider.provider_id, "base_url", value))
            }
          />
        </div>

        <SettingsField
          label={dict.connectorsPage.aiAdmin.apiKey}
          hint={
            provider.has_secret
              ? dict.connectorsPage.aiAdmin.apiKeyKeepHint
              : dict.connectorsPage.aiAdmin.apiKeyPasteHint
          }
          value={provider.api_key_value}
          onChange={(value) =>
            onDraftChange(updateProviderField(draft, provider.provider_id, "api_key_value", value))
          }
          secret
          maskedValue={provider.has_secret ? (provider.masked_secret ?? "••••••") : undefined}
          disabled={disabled}
        />
      </section>

      <section className="grid gap-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="text-sm font-semibold text-foreground">{dict.connectorsPage.aiAdmin.allowedModels}</p>
            <p className="mt-1 text-sm leading-6 text-muted-foreground">
              {dict.connectorsPage.aiAdmin.allowedModelsHint}
            </p>
            {showOpenRouterProviderColumn ? (
              <p className="mt-1 text-sm leading-6 text-muted-foreground">
                {dict.connectorsPage.aiAdmin.openrouterProviderSlugHint}
              </p>
            ) : null}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="outline"
              disabled={disabled || discovering || !canDiscoverModels}
              onClick={onDiscover}
            >
              {discovering
                ? dict.connectorsPage.aiAdmin.discoverModelsLoading
                : dict.connectorsPage.aiAdmin.discoverModels}
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={disabled}
              onClick={() => onDraftChange(addProviderModel(draft, provider.provider_id))}
            >
              {dict.connectorsPage.aiAdmin.addModel}
            </Button>
          </div>
        </div>

        {!canDiscoverModels ? (
          <div className="rounded-xl border border-dashed border-border/70 px-4 py-3 text-sm leading-6 text-muted-foreground">
            {dict.connectorsPage.aiAdmin.discoverModelsRequiresSecret}
          </div>
        ) : null}

        {provider.allowed_models.length === 0 ? (
          <div className="rounded-xl border border-dashed border-border/70 px-4 py-5 text-sm leading-6 text-muted-foreground">
            {dict.connectorsPage.aiAdmin.noModels}
          </div>
        ) : (
          <div className="grid gap-2">
            {/* Column headers */}
            <div
              className={showOpenRouterProviderColumn
                ? "grid grid-cols-[1.7fr_1.25fr_1.2fr_1.25fr_2.5rem_2.5rem_2.5rem_2.5rem] items-center pb-0.5 pr-0.5"
                : "grid grid-cols-[2fr_1fr_1fr_2.5rem_2.5rem_2.5rem] items-center pb-0.5 pr-0.5"}
            >
              <span className="app-kicker pl-3">{dict.connectorsPage.aiAdmin.registryKey}</span>
              <span className="app-kicker pl-3">{dict.connectorsPage.aiAdmin.runtimeModelId}</span>
              <span className="app-kicker pl-3">{dict.connectorsPage.aiAdmin.displayLabel}</span>
              {showOpenRouterProviderColumn ? (
                <span className="app-kicker pl-3">{dict.connectorsPage.aiAdmin.openrouterProviderSlug}</span>
              ) : null}
              {showOpenRouterProviderColumn ? (
                <span className="flex justify-center" aria-label={dict.connectorsPage.aiAdmin.openrouterModelLink}>
                  <ExternalLink className="size-3 text-muted-foreground/50" />
                </span>
              ) : null}
              <span className="flex justify-center" aria-label={dict.connectorsPage.aiAdmin.modelVisibility}>
                <Eye className="size-3 text-muted-foreground/50" />
              </span>
              <span className="flex justify-center" aria-label={dict.connectorsPage.aiAdmin.defaultModel}>
                <Star className="size-3 text-muted-foreground/50" />
              </span>
              <span className="sr-only">{dict.connectorsPage.aiAdmin.removeModel}</span>
            </div>
            {provider.allowed_models.map((model, modelIndex) => (
              <AdminProviderModelCard
                key={`${provider.provider_id}-${modelIndex}`}
                model={model}
                modelIndex={modelIndex}
                disabled={disabled}
                hiddenDefaultWarning={model.is_default && !model.enabled_for_users}
                showOpenRouterProviderField={showOpenRouterProviderColumn}
                onFieldChange={(field, value) =>
                  onDraftChange(updateProviderModelField(draft, provider.provider_id, modelIndex, field, value))
                }
                onRemove={() => onDraftChange(removeProviderModel(draft, provider.provider_id, modelIndex))}
                onSetDefault={() => onDraftChange(setDefaultProviderModel(draft, model.key))}
              />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
