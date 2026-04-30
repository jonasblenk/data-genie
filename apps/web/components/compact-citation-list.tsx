import { ChevronDown, ExternalLink } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { cn } from "@/lib/utils";

type CitationDetail = {
  label: string;
  value: string;
};

export type CompactCitationListItem = {
  id: string;
  title: string;
  secondaryText?: string;
  snippet?: string;
  source: string;
  badgeValue?: string | number;
  badges?: Array<{
    label: string;
    value?: string | number;
  }>;
  sourceUrl?: string | null;
  anchorId?: string;
  details?: CitationDetail[];
};

export function scrollCompactCitationItemIntoView(
  element: HTMLElement | null,
  onOpenItem?: () => void,
) {
  if (typeof window === "undefined") {
    return;
  }

  window.requestAnimationFrame(() => {
    onOpenItem?.();
    element?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  });
}

export function CompactCitationList({
  items,
  badgeLabel,
  emptyTitle,
  emptyBody,
  onOpenItem,
  collapsible = true,
  highlightedItemId,
}: {
  items: CompactCitationListItem[];
  badgeLabel?: string;
  emptyTitle?: string;
  emptyBody?: string;
  onOpenItem?: () => void;
  collapsible?: boolean;
  highlightedItemId?: string | null;
}) {
  if (items.length === 0) {
    if (!emptyTitle || !emptyBody) {
      return null;
    }

    return (
      <div className="app-subtle-card border-dashed p-5 text-sm leading-6 text-muted-foreground">
        <p className="text-sm font-semibold text-foreground">{emptyTitle}</p>
        <p className="mt-2">{emptyBody}</p>
      </div>
    );
  }

  return (
    <Card>
      <CardContent className="py-2 sm:py-2">
        <div className="divide-y divide-border/60">
          {items.map((item) => (
            collapsible ? (
              <details
                key={item.id}
                id={item.anchorId}
                className="group px-0 py-3 transition-colors"
                onToggle={(event) => {
                  if (typeof window === "undefined") {
                    return;
                  }

                  const details = event.currentTarget;
                  if (!details.open) {
                    return;
                  }

                  scrollCompactCitationItemIntoView(onOpenItem ? null : details, onOpenItem);
                }}
              >
                <summary className="flex cursor-pointer list-none items-center gap-3 [&::-webkit-details-marker]:hidden">
                  <CompactCitationListSummary
                    item={item}
                    badgeLabel={badgeLabel}
                    highlighted={highlightedItemId === item.id}
                  />
                  <ChevronDown className="mt-1 h-4 w-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-180" />
                </summary>
                <div className="mt-4 space-y-4">
                  {item.snippet ? (
                    <p className="rounded-xl border border-border/60 bg-background/70 p-4 text-sm leading-7 text-foreground/90">
                      {item.snippet}
                    </p>
                  ) : null}
                  {item.details && item.details.length > 0 ? (
                    <div className="grid gap-3 xl:grid-cols-2">
                      {item.details.map((detail) => (
                        <div key={`${item.id}-${detail.label}`} className="app-subtle-card p-4">
                          <p className="app-kicker">{detail.label}</p>
                          <p className="mt-2 whitespace-pre-wrap wrap-break-word font-mono text-xs text-foreground/90">
                            {detail.value}
                          </p>
                        </div>
                      ))}
                    </div>
                  ) : null}
                </div>
              </details>
            ) : (
              <div
                key={item.id}
                id={item.anchorId}
                className="px-0 py-3 transition-colors"
              >
                <CompactCitationListSummary
                  item={item}
                  badgeLabel={badgeLabel}
                  highlighted={highlightedItemId === item.id}
                />
              </div>
            )
          ))}
        </div>
      </CardContent>
    </Card>
  );
}

function CompactCitationListSummary({
  item,
  badgeLabel,
  highlighted = false,
}: {
  item: CompactCitationListItem;
  badgeLabel?: string;
  highlighted?: boolean;
}) {
  const badges = item.badges ?? [];

  return (
    <div
      className={cn(
        "flex min-w-0 flex-1 items-center gap-3 overflow-hidden rounded-xl px-3 py-1 transition-colors",
        highlighted && "bg-primary/10",
      )}
    >
      {item.sourceUrl ? (
        <a href={item.sourceUrl} target="_blank" rel="noreferrer" className="min-w-0 hover:text-primary">
          <div className="flex min-w-0 items-center gap-1 text-sm font-semibold text-foreground">
            <span className="truncate">{item.title}</span>
            <ExternalLink className="h-3.5 w-3.5 shrink-0 text-primary" />
          </div>
          {item.secondaryText ? (
            <p className="mt-1 truncate text-xs font-normal text-muted-foreground">{item.secondaryText}</p>
          ) : null}
        </a>
      ) : (
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-foreground">{item.title}</p>
          {item.secondaryText ? (
            <p className="mt-1 truncate text-xs text-muted-foreground">{item.secondaryText}</p>
          ) : null}
        </div>
      )}
      <div className="ml-auto flex shrink-0 flex-wrap items-center justify-end gap-2">
        <Badge variant="outline" className="w-fit font">
          {item.source}
        </Badge>
        {item.badgeValue !== undefined && badgeLabel ? (
          <Badge variant="outline" className="w-fit font">
            {badgeLabel}: {item.badgeValue}
          </Badge>
        ) : null}
        {badges.map((badge) => (
          <Badge key={`${item.id}-${badge.label}-${badge.value ?? "label"}`} variant="outline" className="w-fit">
            {badge.value === undefined ? badge.label : `${badge.label}: ${badge.value}`}
          </Badge>
        ))}
      </div>
    </div>
  );
}
