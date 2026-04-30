import { CheckCircle2, XCircle } from "lucide-react";

import { AppSelect } from "@/components/app-select";
import { InputField } from "@/components/input-field";
import { SettingsField } from "@/components/settings-field";
import { cn } from "@/lib/utils";

import { useAdminPageContext } from "../admin-context";
import type { EmbeddingFormDraft } from "./admin-ai-settings-utils";
import {
  getEmbeddingProviderLabel,
  getEmbeddingProviderOptions,
} from "./admin-ai-settings-utils";

type EmbeddingActions = {
  handleSaveEmbeddingSettings: (event: React.FormEvent<HTMLFormElement>) => Promise<void>;
  setEmbeddingDraft: React.Dispatch<React.SetStateAction<EmbeddingFormDraft>>;
};

type EmbeddingState = {
  embeddingDraft: EmbeddingFormDraft;
  isSavingEmbedding: boolean;
};

export function AdminEmbeddingsTab({
  actions,
  state,
}: {
  actions: EmbeddingActions;
  state: EmbeddingState;
}) {
  const { adminAccessRequired, dict } = useAdminPageContext();
  const disabled = adminAccessRequired || state.isSavingEmbedding;
  const providerDisabled = state.embeddingDraft.provider_id === "disabled";

  return (
    <form id="admin-embeddings-form" className="space-y-6" onSubmit={(event) => void actions.handleSaveEmbeddingSettings(event)}>
      {/* Live status header */}
      <div className="app-shell-card overflow-hidden">
        <div
          className={cn(
            "flex items-center gap-3 px-6 py-4 text-sm",
            providerDisabled
              ? "text-muted-foreground"
              : state.embeddingDraft.has_secret
                ? "text-foreground"
                : "text-amber-600",
          )}
        >
          {providerDisabled ? null : state.embeddingDraft.has_secret ? (
            <CheckCircle2 className="h-4 w-4 shrink-0 text-green-600/70 dark:text-green-500/55" />
          ) : (
            <XCircle className="h-4 w-4 shrink-0" />
          )}
          <span className="font-medium">
            {providerDisabled
              ? dict.connectorsPage.aiAdmin.embeddingDisabled
              : `${getEmbeddingProviderLabel(state.embeddingDraft.provider_id, dict)} · ${state.embeddingDraft.model_id ?? "default model"}`}
          </span>
          <span
            className={cn(
              "ml-auto shrink-0 rounded-full px-2.5 py-0.5 text-xs font-medium",
              providerDisabled
                ? "bg-muted text-muted-foreground"
                : state.embeddingDraft.has_secret
                  ? "bg-green-600/10 text-green-700 dark:bg-green-500/10 dark:text-green-700"
                  : "bg-amber-500/10 text-amber-600",
            )}
          >
            {providerDisabled
              ? dict.connectorsPage.aiAdmin.embeddingDisabled
              : state.embeddingDraft.has_secret
                ? dict.connectorsPage.aiAdmin.secretConfigured
                : dict.connectorsPage.aiAdmin.secretMissing}
          </span>
        </div>
      </div>

      {/* Settings form */}
      <div className="app-shell-card p-6">
        <div className="mb-5">
          <h2 className="text-sm font-semibold text-foreground">
            {dict.connectorsPage.aiAdmin.embeddingSettingsTitle}
          </h2>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {dict.connectorsPage.aiAdmin.embeddingSettingsDescription}
          </p>
        </div>

        <div className="space-y-5">
          <div className="grid gap-4 md:grid-cols-2">
            <AppSelect
              label={dict.connectorsPage.aiAdmin.providerLabel}
              name="embedding-provider"
              ariaLabel={dict.connectorsPage.aiAdmin.providerLabel}
              value={state.embeddingDraft.provider_id}
              options={getEmbeddingProviderOptions(dict)}
              disabled={disabled}
              onChange={(value) =>
                actions.setEmbeddingDraft((current) => ({
                  ...current,
                  provider_id: value as EmbeddingFormDraft["provider_id"],
                }))
              }
            />

            <InputField
              label={dict.connectorsPage.aiAdmin.timeoutSeconds}
              type="number"
              step="0.1"
              disabled={disabled}
              value={state.embeddingDraft.timeout_seconds}
              onChange={(value) => {
                actions.setEmbeddingDraft((current) => ({
                  ...current,
                  timeout_seconds: Number(value),
                }));
              }}
            />
          </div>

          <div className={cn("space-y-5", providerDisabled && "pointer-events-none opacity-50")}>
            <div className="grid gap-4 md:grid-cols-2">
              <SettingsField
                label={dict.connectorsPage.aiAdmin.baseUrl}
                value={state.embeddingDraft.base_url ?? ""}
                disabled={disabled || providerDisabled}
                onChange={(value) => {
                  actions.setEmbeddingDraft((current) => ({
                    ...current,
                    base_url: value.trim() || null,
                  }));
                }}
              />

              <InputField
                label={dict.connectorsPage.aiAdmin.modelId}
                disabled={disabled || providerDisabled}
                value={state.embeddingDraft.model_id ?? ""}
                onChange={(value) => {
                  const trimmed = value.trim();
                  actions.setEmbeddingDraft((current) => ({
                    ...current,
                    model_id: trimmed ? trimmed : null,
                  }));
                }}
              />
            </div>

            <SettingsField
              label={dict.connectorsPage.aiAdmin.apiKey}
              hint={
                state.embeddingDraft.has_secret
                  ? dict.connectorsPage.aiAdmin.apiKeyKeepHint
                  : dict.connectorsPage.aiAdmin.apiKeyPasteHint
              }
              value={state.embeddingDraft.api_key_value}
              onChange={(value) => {
                actions.setEmbeddingDraft((current) => ({
                  ...current,
                  api_key_value: value,
                }));
              }}
              secret
              maskedValue={state.embeddingDraft.has_secret ? (state.embeddingDraft.masked_secret ?? "••••••") : undefined}
              disabled={disabled || providerDisabled}
            />
          </div>

          <div
            className={cn(
              "rounded-xl border border-border/60 bg-background/60 px-4 py-3 text-xs leading-5 text-muted-foreground",
            )}
          >
            {providerDisabled
              ? dict.connectorsPage.aiAdmin.embeddingsDisabledHint
              : dict.connectorsPage.aiAdmin.embeddingsEnabledHint}
          </div>
        </div>
      </div>
    </form>
  );
}
