import { useDeferredValue, useEffect, useId, useMemo, useState } from "react";

import { AlertTriangle, Search } from "lucide-react";

import { AppSelect } from "@/components/app-select";
import { Button } from "@/components/ui/button";
import { DialogShell } from "@/components/ui/dialog";
import type { AdminDiscoveredProviderModelRecord } from "@/lib/api";
import { cn } from "@/lib/utils";

import { useAdminPageContext } from "../admin-context";
import { formatDateTime } from "../utils/date-time";

export type DiscoveredProviderModelsDialogState = {
  matchedCount: number;
  models: AdminDiscoveredProviderModelRecord[];
  providerId: string;
  providerLabel: string;
  remainingCapacity: number;
};

export function AdminDiscoveredProviderModelsDialog({
  open,
  state,
  onClose,
  onImport,
}: {
  open: boolean;
  state: DiscoveredProviderModelsDialogState | null;
  onClose: () => void;
  onImport: (selectedKeys: string[]) => void;
}) {
  const { dict } = useAdminPageContext();
  const formId = useId();
  const [query, setQuery] = useState("");
  const [selectedKeys, setSelectedKeys] = useState<string[]>([]);
  const [sortBy, setSortBy] = useState<"release-date" | "name">("release-date");
  const deferredQuery = useDeferredValue(query);

  useEffect(() => {
    if (!open || state === null) {
      setQuery("");
      setSelectedKeys([]);
      return;
    }

    setQuery("");
    setSortBy("release-date");
    setSelectedKeys([]);
  }, [open, state]);

  const visibleModels = useMemo(() => {
    if (state === null) {
      return [];
    }
    const normalizedQuery = deferredQuery.trim().toLowerCase();
    const filteredModels = !normalizedQuery
      ? state.models
      : state.models.filter((model) => {
          const label = model.label.toLowerCase();
          const modelId = model.model_id.toLowerCase();
          return (
            label.includes(normalizedQuery) || modelId.includes(normalizedQuery)
          );
        });

    return [...filteredModels].sort((left, right) => {
      if (sortBy === "name") {
        return (
          left.label.localeCompare(right.label) ||
          left.model_id.localeCompare(right.model_id)
        );
      }

      const leftRelease = left.released_at
        ? new Date(left.released_at).getTime()
        : Number.NEGATIVE_INFINITY;
      const rightRelease = right.released_at
        ? new Date(right.released_at).getTime()
        : Number.NEGATIVE_INFINITY;
      if (leftRelease !== rightRelease) {
        return rightRelease - leftRelease;
      }
      return (
        left.label.localeCompare(right.label) ||
        left.model_id.localeCompare(right.model_id)
      );
    });
  }, [deferredQuery, sortBy, state]);

  const selectedKeySet = useMemo(() => new Set(selectedKeys), [selectedKeys]);
  const selectionLimitReached =
    state !== null && selectedKeys.length >= state.remainingCapacity;

  function toggleModel(modelKey: string) {
    setSelectedKeys((current) => {
      if (current.includes(modelKey)) {
        return current.filter((key) => key !== modelKey);
      }
      if (state === null || current.length >= state.remainingCapacity) {
        return current;
      }
      return [...current, modelKey];
    });
  }

  if (state === null) {
    return null;
  }

  return (
    <DialogShell
      open={open}
      onClose={onClose}
      wide
      title={dict.connectorsPage.aiAdmin.discoveredModelsDialogTitle.replace(
        "{provider}",
        state.providerLabel,
      )}
      description={
        dict.connectorsPage.aiAdmin.discoveredModelsDialogDescription
      }
      footer={
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="h-1.5 w-24 overflow-hidden rounded-full bg-border/50">
              <div
                className={cn(
                  "h-full rounded-full transition-all duration-300",
                  selectedKeys.length >= state.remainingCapacity
                    ? "bg-amber-500"
                    : "bg-primary",
                )}
                style={{
                  width: `${state.remainingCapacity > 0 ? Math.min(100, (selectedKeys.length / state.remainingCapacity) * 100) : 0}%`,
                }}
              />
            </div>
            <p className="text-sm text-muted-foreground">
              {dict.connectorsPage.aiAdmin.discoveredModelsSelected
                .replace("{selected}", String(selectedKeys.length))
                .replace("{capacity}", String(state.remainingCapacity))}
            </p>
          </div>
          <div className="flex gap-2">
            <Button type="button" variant="outline" onClick={onClose}>
              {dict.connectorsPage.actions.cancel}
            </Button>
            <Button
              type="submit"
              form={formId}
              disabled={selectedKeys.length === 0}
            >
              {dict.connectorsPage.aiAdmin.importDiscoveredModels.replace(
                "{count}",
                String(selectedKeys.length),
              )}
            </Button>
          </div>
        </div>
      }
    >
      <form
        id={formId}
        className="grid gap-4"
        onSubmit={(event) => {
          event.preventDefault();
          onImport(selectedKeys);
        }}
      >
        <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_auto_auto_auto] lg:items-end">
          <label className="block space-y-2">
            <span className="app-kicker">
              {dict.connectorsPage.aiAdmin.searchDiscoveredModels}
            </span>
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
              <input
                className="app-input pl-9"
                placeholder={
                  dict.connectorsPage.aiAdmin.searchDiscoveredModelsPlaceholder
                }
                value={query}
                onChange={(event) => setQuery(event.currentTarget.value)}
              />
            </div>
          </label>
          <div className="block space-y-2">
            <span className="app-kicker">
              {dict.connectorsPage.aiAdmin.sortDiscoveredModels}
            </span>
            <AppSelect
              name="sort-discovered-models"
              ariaLabel={dict.connectorsPage.aiAdmin.sortDiscoveredModels}
              value={sortBy}
              className="min-w-40"
              options={[
                {
                  value: "release-date",
                  label:
                    dict.connectorsPage.aiAdmin.sortDiscoveredModelsReleaseDate,
                },
                {
                  value: "name",
                  label: dict.connectorsPage.aiAdmin.sortDiscoveredModelsName,
                },
              ]}
              onChange={(value) => setSortBy(value as "release-date" | "name")}
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 rounded-xl border border-border/50 bg-muted/30 px-4 py-3">
          <span className="text-sm text-muted-foreground">
            <span className="font-semibold tabular-nums text-foreground">
              {state.models.length}
            </span>{" "}
            {dict.connectorsPage.aiAdmin.discoveredModelsNewLabel}
          </span>
          <span
            className="hidden h-3.5 w-px bg-border/70 sm:block"
            aria-hidden="true"
          />
          <span className="text-sm text-muted-foreground">
            <span className="font-semibold tabular-nums text-foreground">
              {state.matchedCount}
            </span>{" "}
            {dict.connectorsPage.aiAdmin.discoveredModelsMatchedLabel}
          </span>
          <span
            className="hidden h-3.5 w-px bg-border/70 sm:block"
            aria-hidden="true"
          />
          <span className="text-sm text-muted-foreground">
            <span
              className={cn(
                "font-semibold tabular-nums",
                state.remainingCapacity === 0
                  ? "text-amber-500"
                  : "text-foreground",
              )}
            >
              {state.remainingCapacity}
            </span>{" "}
            {dict.connectorsPage.aiAdmin.discoveredModelsSlotsLabel}
          </span>
        </div>

        {state.remainingCapacity === 0 ? (
          <div className="flex items-start gap-3 rounded-xl border border-amber-500/25 bg-amber-500/[0.07] px-4 py-3 text-sm leading-6 text-muted-foreground">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-500/80" />
            <p>{dict.connectorsPage.aiAdmin.discoveredModelsCapacityReached}</p>
          </div>
        ) : null}

        <div className="grid max-h-112 gap-2 overflow-y-auto pr-1">
          {visibleModels.length === 0 ? (
            <div className="rounded-xl border border-dashed border-border/70 px-4 py-8 text-sm leading-6 text-muted-foreground">
              {dict.connectorsPage.aiAdmin.discoveredModelsEmpty}
            </div>
          ) : (
            visibleModels.map((model) => {
              const checked = selectedKeySet.has(model.key);
              const disabled = !checked && selectionLimitReached;
              const secondaryLabel =
                model.label !== model.model_id ? model.model_id : null;
              return (
                <label
                  key={model.key}
                  className={cn(
                    "flex items-center gap-3 rounded-xl border px-3 py-2.5 transition-colors",
                    checked
                      ? "cursor-pointer border-primary/30 bg-primary/6 hover:border-primary/40"
                      : disabled
                        ? "cursor-not-allowed border-border/40 bg-background/40 opacity-40"
                        : "cursor-pointer border-border/60 bg-background/70 hover:border-border",
                  )}
                >
                  <input
                    type="checkbox"
                    className="h-4 w-4 shrink-0 accent-primary"
                    checked={checked}
                    disabled={disabled}
                    onChange={() => toggleModel(model.key)}
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-3">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-semibold text-foreground">
                          {model.label}
                        </p>
                        {secondaryLabel ? (
                          <p className="truncate font-mono text-xs text-muted-foreground">
                            {secondaryLabel}
                          </p>
                        ) : null}
                      </div>
                      {model.released_at ? (
                        <span className="shrink-0 text-xs text-muted-foreground">
                          {formatDateTime(model.released_at)}
                        </span>
                      ) : null}
                    </div>
                  </div>
                </label>
              );
            })
          )}
        </div>
      </form>
    </DialogShell>
  );
}
