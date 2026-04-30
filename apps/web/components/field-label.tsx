import { CircleHelp } from "lucide-react";

import { FloatingTooltip } from "@/components/ui/floating-tooltip";

/**
 * A kicker-style label with an optional tooltip hint icon.
 * Use as a standalone label above any input (AppSelect, input, etc.)
 * or as the label element for a single input via `htmlFor`.
 */
export function FieldLabel({
  children,
  hint,
  htmlFor,
}: {
  children: React.ReactNode;
  hint?: string;
  htmlFor?: string;
}) {
  return (
    <FloatingTooltip content={hint}>
      <div className="flex items-center gap-1.5 ml-2">
        <label htmlFor={htmlFor} className="app-kicker">
          {children}
        </label>
        {hint ? (
          <button
            type="button"
            className="text-muted-foreground/60 transition-colors hover:text-muted-foreground"
          >
            <CircleHelp className="h-3.5 w-3.5" aria-hidden="true" />
            <span className="sr-only">More information</span>
          </button>
        ) : null}
      </div>
    </FloatingTooltip>
  );
}
