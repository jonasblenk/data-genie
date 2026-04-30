import { CheckCircle2, ChevronDown, KeyRound, XCircle } from "lucide-react";
import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

import { useAdminPageContext } from "../admin-context";
import type { EditableProviderRegistryDraft } from "./admin-ai-settings-utils";
import {
  getProviderInitialAccordionValue,
  updateProviderField,
} from "./admin-ai-settings-utils";
import { AdminProviderPanel } from "./admin-provider-panel";
import { ProviderLogo } from "./provider-logo";

export function AdminProviderAccordion({
  draft,
  discoveringProviderId,
  disabled,
  onDiscoverProvider,
  onDraftChange,
}: {
  draft: EditableProviderRegistryDraft;
  discoveringProviderId: string | null;
  disabled: boolean;
  onDiscoverProvider: (
    providerId: EditableProviderRegistryDraft["providers"][number]["provider_id"],
  ) => void;
  onDraftChange: (next: EditableProviderRegistryDraft) => void;
}) {
  const { dict } = useAdminPageContext();
  const [openProviderId, setOpenProviderId] = useState(() =>
    getProviderInitialAccordionValue(draft),
  );

  useEffect(() => {
    if (
      openProviderId &&
      !draft.providers.some((p) => p.provider_id === openProviderId)
    ) {
      setOpenProviderId("");
    }
  }, [draft, openProviderId]);

  return (
    <div className="app-shell-card overflow-hidden">
      {draft.providers.map((provider, index) => {
        const open = provider.provider_id === openProviderId;
        const userSelectableCount = provider.allowed_models.filter(
          (m) => m.enabled_for_users,
        ).length;
        const totalModels = provider.allowed_models.length;

        return (
          <div
            key={provider.provider_id}
            className={cn(
              "transition-shadow",
              index > 0 ? "border-t border-border/60" : "",
            )}
          >
            {/* Provider card header — clickable toggle */}
            <button
              type="button"
              aria-expanded={open}
              onClick={() =>
                setOpenProviderId((cur) =>
                  cur === provider.provider_id ? "" : provider.provider_id,
                )
              }
              className="flex w-full items-center gap-4 px-5 py-4 text-left"
            >
              {/* Provider logo */}
              <div className="relative shrink-0">
                <ProviderLogo providerId={provider.provider_id} />
                {/* Status dot overlay */}
                <span
                  className={cn(
                    "absolute -bottom-0.5 -right-0.5 h-2 w-2 rounded-full ring-1 ring-background",
                    !provider.enabled
                      ? "bg-muted-foreground/50"
                      : provider.runtime_supported
                        ? "bg-green-500"
                        : "bg-amber-400",
                  )}
                />
              </div>

              {/* Name + badges */}
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-semibold text-foreground">
                    {provider.display_name}
                  </span>
                </div>
                <div className="mt-0.5 flex flex-wrap gap-x-4 gap-y-0.5 text-xs text-muted-foreground">
                  <span>
                    {dict.connectorsPage.aiAdmin.providerModelsConfigured.replace(
                      "{count}",
                      String(totalModels),
                    )}
                  </span>
                  <span>
                    {dict.connectorsPage.aiAdmin.providerUserSelectable.replace(
                      "{count}",
                      String(userSelectableCount),
                    )}
                  </span>
                  {provider.base_url ? (
                    <span className="font-mono">{provider.base_url}</span>
                  ) : null}
                </div>
              </div>

              {/* Key status */}
              <div className="flex shrink-0 items-center gap-1.5 text-xs">
                {provider.has_secret ? (
                  <span className="flex items-center gap-1 text-green-600/70 dark:text-green-500/50">
                    <KeyRound className="h-3 w-3" />
                    <CheckCircle2 className="h-3 w-3" />
                  </span>
                ) : (
                  <span className="flex items-center gap-1 text-muted-foreground/60">
                    <KeyRound className="h-3 w-3" />
                    <XCircle className="h-3 w-3" />
                  </span>
                )}
              </div>
              {/* Enable/disable toggle — stops accordion click propagation */}
              <button
                type="button"
                aria-pressed={provider.enabled}
                onClick={(e) => {
                  e.stopPropagation();
                  onDraftChange(
                    updateProviderField(
                      draft,
                      provider.provider_id,
                      "enabled",
                      !provider.enabled,
                    ),
                  );
                }}
                disabled={disabled}
                className={cn(
                  "app-select-shell h-7 shrink-0 rounded-md px-2.5 text-xs",
                  provider.enabled
                    ? "border-primary/45 bg-accent/55 text-accent-foreground"
                    : "text-muted-foreground",
                  disabled && "cursor-not-allowed opacity-60",
                )}
              >
                {provider.enabled
                  ? dict.connectorsPage.aiAdmin.enabled
                  : dict.connectorsPage.aiAdmin.disabled}
              </button>
              <ChevronDown
                className={cn(
                  "h-4 w-4 shrink-0 text-muted-foreground transition-transform duration-150",
                  open && "rotate-180",
                )}
              />
            </button>

            {/* Inline drawer */}
            {open ? (
              <AdminProviderPanel
                provider={provider}
                draft={draft}
                disabled={disabled}
                discovering={discoveringProviderId === provider.provider_id}
                onDiscover={() => onDiscoverProvider(provider.provider_id)}
                onDraftChange={onDraftChange}
              />
            ) : null}
          </div>
        );
      })}
    </div>
  );
}
