import { ExternalLink } from "lucide-react";
import { useState } from "react";

import { Badge, badgeVariants } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export type ApprovalUpdateCard = {
  id: string;
  label: string;
  value: string;
  editable?: boolean;
};

export function InlineApprovalPreview({
  title,
  statusChipLabel,
  updatesLabel,
  updateCards,
  detailChips,
  connectLabel,
  createLabel,
  approveAndExecuteActionLabel,
  rejectActionLabel,
  executeActionLabel,
  busyLabel,
  canCreate,
  canConnect,
  canApproveAndExecute,
  canReject,
  canExecute,
  pending,
  onConnect,
  onCreate,
  onApproveAndExecute,
  onReject,
  onExecute,
}: {
  title: string;
  statusChipLabel: string;
  updatesLabel: string;
  updateCards: ApprovalUpdateCard[];
  detailChips: {
    label: string;
    value: string;
    href?: string | null;
  }[];
  connectLabel: string;
  createLabel: string;
  approveAndExecuteActionLabel: string;
  rejectActionLabel: string;
  executeActionLabel: string;
  busyLabel: string;
  canCreate: boolean;
  canConnect: boolean;
  canApproveAndExecute: boolean;
  canReject: boolean;
  canExecute: boolean;
  pending: boolean;
  onConnect: () => void;
  onCreate: (edits: Record<string, string>) => void;
  onApproveAndExecute: (edits: Record<string, string>) => void;
  onReject: () => void;
  onExecute: (edits: Record<string, string>) => void;
}) {
  const [edits, setEdits] = useState<Record<string, string>>({});

  function getCardValue(card: ApprovalUpdateCard) {
    return card.id in edits ? edits[card.id] : card.value;
  }

  const hasActions =
    canConnect || canCreate || canApproveAndExecute || canReject || canExecute;

  return (
    <div className="self-center">
      <div
        className={`max-w-[52rem] rounded-[1.6rem] border border-border/70 bg-card/90 p-5 text-foreground shadow-sm backdrop-blur-sm ${hasActions ? "" : "pb-4"}`}
      >
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="outline" className="border-border/80 bg-background/70 text-foreground">
            {statusChipLabel}
          </Badge>
          {detailChips.map((chip) => (
            <ApprovalDetailChip
              key={`${chip.label}:${chip.value}`}
              value={chip.value}
              href={chip.href}
            />
          ))}
        </div>
        <div className="mt-4">
          <p className="text-sm font-semibold">{title}</p>
        </div>
        <div className="mt-4">
          <p className="text-[11px] uppercase tracking-[0.16em] text-muted-foreground">{updatesLabel}</p>
          <div className="mt-3 grid gap-3">
            {updateCards.map((card) => (
              <div
                key={card.id}
                className="rounded-2xl border border-border/70 bg-background/60 p-4"
              >
                <p className="text-[11px] uppercase tracking-[0.16em] text-muted-foreground">{card.label}</p>
                {card.editable && (canApproveAndExecute || canCreate || canExecute) ? (
                  <textarea
                    className="mt-3 w-full resize-none whitespace-pre-wrap rounded-lg bg-transparent text-sm leading-7 text-foreground outline-none focus:ring-1 focus:ring-ring"
                    rows={Math.max(3, getCardValue(card).split("\n").length)}
                    value={getCardValue(card)}
                    disabled={pending}
                    onChange={(e) => setEdits((prev) => ({ ...prev, [card.id]: e.target.value }))}
                  />
                ) : (
                  <p className="mt-3 whitespace-pre-wrap text-sm leading-7 text-foreground">{getCardValue(card)}</p>
                )}
              </div>
            ))}
          </div>
        </div>
        {hasActions ? (
          <div className="mt-4 flex flex-wrap gap-2">
            {canConnect ? (
              <Button type="button" disabled={pending} onClick={onConnect}>
                {pending ? busyLabel : connectLabel}
              </Button>
            ) : null}
            {canCreate ? (
              <Button type="button" disabled={pending} onClick={() => onCreate(edits)}>
                {pending ? busyLabel : createLabel}
              </Button>
            ) : null}
            {canApproveAndExecute ? (
              <Button type="button" disabled={pending} onClick={() => onApproveAndExecute(edits)}>
                {pending ? busyLabel : approveAndExecuteActionLabel}
              </Button>
            ) : null}
            {canReject ? (
              <Button type="button" variant="outline" disabled={pending} onClick={onReject}>
                {pending ? busyLabel : rejectActionLabel}
              </Button>
            ) : null}
            {canExecute ? (
              <Button type="button" disabled={pending} onClick={() => onExecute(edits)}>
                {pending ? busyLabel : executeActionLabel}
              </Button>
            ) : null}
          </div>
        ) : null}
      </div>
    </div>
  );
}

function ApprovalDetailChip({ value, href }: { value: string; href?: string | null }) {
  if (href) {
    return (
      <a
        className={cn(
          badgeVariants({ variant: "outline" }),
          "cursor-pointer gap-1 border-border/80 bg-background/70 text-foreground hover:border-border hover:bg-background/80",
        )}
        href={href}
        rel="noreferrer"
        target="_blank"
      >
        <span>{value}</span>
        <ExternalLink className="h-3.5 w-3.5 shrink-0 text-primary" />
      </a>
    );
  }

  return (
    <Badge variant="outline" className="border-border/80 bg-background/70 text-foreground">
      {value}
    </Badge>
  );
}
