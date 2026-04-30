import { MoreHorizontal } from "lucide-react";
import { createContext, useCallback, useContext, useState } from "react";

import { cn } from "@/lib/utils";

// ─── Context ──────────────────────────────────────────────────────────────────

const CloseContext = createContext<(() => void) | undefined>(undefined);

// ─── OverflowMenuSeparator ────────────────────────────────────────────────────

export function OverflowMenuSeparator() {
  return <div role="separator" className="my-1 h-px bg-border" />;
}

// ─── OverflowMenuItem ─────────────────────────────────────────────────────────

export function OverflowMenuItem({
  children,
  icon: Icon,
  disabled,
  variant = "default",
  onClick,
}: {
  children: React.ReactNode;
  icon?: React.ComponentType<{ className?: string }>;
  disabled?: boolean;
  variant?: "default" | "destructive";
  onClick?: () => void;
}) {
  const close = useContext(CloseContext);

  function handleClick() {
    onClick?.();
    close?.();
  }

  return (
    <button
      type="button"
      role="menuitem"
      disabled={disabled}
      onClick={handleClick}
      className={cn(
        "flex w-full items-center rounded-lg px-3 py-2 text-left text-sm transition-colors hover:bg-muted disabled:opacity-50",
        variant === "destructive" ? "text-destructive" : "text-foreground",
      )}
    >
      {Icon && <Icon className="mr-2 h-4 w-4 shrink-0" />}
      {children}
    </button>
  );
}

// ─── OverflowMenuPanel ────────────────────────────────────────────────────────

/**
 * The styled panel container. Use this when you need full control over
 * positioning (e.g. fixed/portal menus). `onClose` is provided to children via
 * context so `OverflowMenuItem` auto-closes the menu after its `onClick`.
 */
export function OverflowMenuPanel({
  children,
  className,
  style,
  onClose,
  ariaLabel,
}: {
  children: React.ReactNode;
  className?: string;
  style?: React.CSSProperties;
  onClose?: () => void;
  ariaLabel?: string;
}) {
  return (
    <CloseContext.Provider value={onClose}>
      <div
        role="menu"
        aria-label={ariaLabel}
        className={cn("rounded-xl border border-border bg-card p-1 shadow-lg", className)}
        style={style}
        onClick={(e) => e.stopPropagation()}
      >
        {children}
      </div>
    </CloseContext.Provider>
  );
}

// ─── OverflowMenu ─────────────────────────────────────────────────────────────

/**
 * Self-contained overflow menu: renders a MoreHorizontal trigger button and an
 * absolute-positioned dropdown. Children are `OverflowMenuItem` /
 * `OverflowMenuSeparator` elements; they auto-close the menu after clicking.
 */
export function OverflowMenu({
  children,
  ariaLabel = "More actions",
  align = "right",
  triggerClassName,
}: {
  children: React.ReactNode;
  ariaLabel?: string;
  align?: "left" | "right";
  triggerClassName?: string;
}) {
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);

  return (
    <div className="relative">
      <button
        type="button"
        aria-label={ariaLabel}
        aria-expanded={open}
        aria-haspopup="menu"
        onClick={() => setOpen((v) => !v)}
        className={cn(
          "flex h-7 w-7 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground",
          triggerClassName,
        )}
      >
        <MoreHorizontal className="h-4 w-4" />
      </button>

      {open && (
        <>
          <div className="fixed inset-0 z-10" onClick={close} aria-hidden="true" />
          <OverflowMenuPanel
            ariaLabel={ariaLabel}
            onClose={close}
            className={cn(
              "absolute top-8 z-20 min-w-44 origin-top-right",
              align === "right" ? "right-0" : "left-0",
            )}
          >
            {children}
          </OverflowMenuPanel>
        </>
      )}
    </div>
  );
}
