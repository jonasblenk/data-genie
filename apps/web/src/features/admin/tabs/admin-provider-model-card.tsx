import { ExternalLink, Eye, EyeOff, Star, X } from "lucide-react";

import { cn } from "@/lib/utils";
import { useAdminPageContext } from "../admin-context";
import type { EditableProviderModelDraft } from "./admin-ai-settings-utils";

function buildOpenRouterModelUrl(modelId: string): string | null {
  const normalized = modelId.trim();
  if (!normalized || !normalized.includes("/")) {
    return null;
  }
  return `https://openrouter.ai/${encodeURI(normalized)}`;
}

export function AdminProviderModelCard({
  model,
  modelIndex: _modelIndex,
  disabled,
  hiddenDefaultWarning,
  showOpenRouterProviderField,
  onFieldChange,
  onRemove,
  onSetDefault,
}: {
  model: EditableProviderModelDraft;
  modelIndex: number;
  disabled: boolean;
  hiddenDefaultWarning: boolean;
  showOpenRouterProviderField: boolean;
  onFieldChange: <K extends keyof EditableProviderModelDraft>(
    field: K,
    value: EditableProviderModelDraft[K],
  ) => void;
  onRemove: () => void;
  onSetDefault: () => void;
}) {
  const { dict } = useAdminPageContext();
  const cellInput =
    "min-w-0 bg-transparent py-2.5 pl-3 pr-2 font-mono text-xs outline-none placeholder:text-muted-foreground/35 focus:bg-muted/30 disabled:cursor-not-allowed disabled:opacity-50";
  const openRouterModelUrl = showOpenRouterProviderField
    ? buildOpenRouterModelUrl(model.model_id)
    : null;

  return (
    <div>
      <div
        className={cn(
          "items-stretch divide-x divide-border/40 overflow-hidden rounded-xl border border-border/50 bg-card/40 transition-colors hover:border-border/80",
          showOpenRouterProviderField
            ? "grid grid-cols-[1.7fr_1.25fr_1.2fr_1.25fr_2.5rem_2.5rem_2.5rem_2.5rem]"
            : "grid grid-cols-[2fr_1fr_1fr_2.5rem_2.5rem_2.5rem]",
        )}
      >
        <input
          className={cellInput}
          value={model.key}
          disabled={disabled}
          aria-label={dict.connectorsPage.aiAdmin.registryKey}
          placeholder="registry:key"
          onChange={(e) => onFieldChange("key", e.currentTarget.value)}
        />
        <input
          className={cellInput}
          value={model.model_id}
          disabled={disabled}
          aria-label={dict.connectorsPage.aiAdmin.runtimeModelId}
          placeholder="model-id"
          onChange={(e) => onFieldChange("model_id", e.currentTarget.value)}
        />
        <input
          className={cellInput}
          value={model.label}
          disabled={disabled}
          aria-label={dict.connectorsPage.aiAdmin.displayLabel}
          placeholder="Label"
          onChange={(e) => onFieldChange("label", e.currentTarget.value)}
        />
        {showOpenRouterProviderField ? (
          <input
            className={cellInput}
            value={model.openrouter_provider_slug ?? ""}
            disabled={disabled}
            aria-label={dict.connectorsPage.aiAdmin.openrouterProviderSlug}
            placeholder={dict.connectorsPage.aiAdmin.openrouterProviderPlaceholder}
            onChange={(e) => onFieldChange("openrouter_provider_slug", e.currentTarget.value || null)}
          />
        ) : null}
        {showOpenRouterProviderField ? (
          <div className="flex items-center justify-center">
            {openRouterModelUrl ? (
              <a
                href={openRouterModelUrl}
                target="_blank"
                rel="noreferrer"
                aria-label={dict.connectorsPage.aiAdmin.openrouterModelLink}
                className="rounded-md p-1 text-muted-foreground transition-colors hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40"
              >
                <ExternalLink className="size-3.5" />
              </a>
            ) : null}
          </div>
        ) : null}

        {/* Visibility toggle */}
        <button
          type="button"
          aria-pressed={model.enabled_for_users}
          aria-label={
            model.enabled_for_users
              ? dict.connectorsPage.aiAdmin.modelVisibilitySelectable
              : dict.connectorsPage.aiAdmin.modelVisibilityHidden
          }
          disabled={disabled}
          onClick={() => onFieldChange("enabled_for_users", !model.enabled_for_users)}
          className={cn(
            "flex items-center justify-center transition-colors disabled:cursor-not-allowed disabled:opacity-50",
            model.enabled_for_users
              ? "text-foreground/65 hover:text-foreground"
              : "text-muted-foreground/30 hover:text-muted-foreground/70",
          )}
        >
          {model.enabled_for_users ? (
            <Eye className="size-3.5" />
          ) : (
            <EyeOff className="size-3.5" />
          )}
        </button>

        {/* Default */}
        <button
          type="button"
          aria-pressed={model.is_default}
          aria-label={
            model.is_default
              ? dict.connectorsPage.aiAdmin.defaultModelBadge
              : dict.connectorsPage.aiAdmin.setDefaultModel
          }
          disabled={disabled || model.is_default}
          onClick={onSetDefault}
          className={cn(
            "flex items-center justify-center transition-colors disabled:cursor-not-allowed",
            model.is_default
              ? "text-amber-500"
              : "text-muted-foreground/30 hover:text-amber-400 disabled:opacity-50",
          )}
        >
          <Star className={cn("size-3.5", model.is_default && "fill-current")} />
        </button>

        {/* Remove */}
        <button
          type="button"
          disabled={disabled}
          onClick={onRemove}
          aria-label={dict.connectorsPage.aiAdmin.removeModel}
          className="flex items-center justify-center text-muted-foreground/30 transition-colors hover:text-red-900 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <X className="size-3.5" />
        </button>
      </div>
      {hiddenDefaultWarning ? (
        <div className="mt-1 rounded-xl border border-primary/20 bg-primary/8 px-3 py-1.5 text-xs leading-5 text-muted-foreground">
          {dict.connectorsPage.aiAdmin.hiddenDefaultWarning}
        </div>
      ) : null}
    </div>
  );
}
