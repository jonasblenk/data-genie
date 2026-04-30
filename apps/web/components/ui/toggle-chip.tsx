import { CircleHelp } from "lucide-react";

import { cn } from "@/lib/utils";
import { FloatingTooltip } from "@/components/ui/floating-tooltip";

export function ToggleChip({
  checked,
  description,
  disabled = false,
  name,
  onCheckedChange,
  title,
  value = "enabled",
}: {
  checked: boolean;
  description: string;
  disabled?: boolean;
  name?: string;
  onCheckedChange: (checked: boolean) => void;
  title: string;
  value?: string;
}) {
  return (
    <FloatingTooltip content={description} className="inline-flex max-w-full">
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={title}
        disabled={disabled}
        className={cn(
          "app-select-shell h-8 max-w-full rounded-md px-2.5",
          checked && "border-primary/45 bg-accent/55 text-accent-foreground",
          disabled && "cursor-not-allowed opacity-60 hover:bg-background/80",
        )}
        onClick={() => {
          if (disabled) {
            return;
          }
          onCheckedChange(!checked);
        }}
      >
        <span className="app-select-label">{title}</span>
        <CircleHelp className="h-3.5 w-3.5 shrink-0 text-muted-foreground/70" aria-hidden="true" />
      </button>
      {checked && name ? <input type="hidden" name={name} value={value} /> : null}
    </FloatingTooltip>
  );
}
