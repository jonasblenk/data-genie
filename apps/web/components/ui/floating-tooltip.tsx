import { createPortal } from "react-dom";
import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";

import { cn } from "@/lib/utils";

type FloatingTooltipStyle = {
  top: number;
  left: number;
  minWidth: number;
  maxWidth: number;
  maxHeight: number;
};

/**
 * Wraps any trigger element and shows a floating tooltip panel on hover/focus.
 * Renders via portal so it escapes any overflow:hidden ancestors.
 */
export function FloatingTooltip({
  content,
  children,
  className,
}: {
  content: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  const tooltipId = useId();
  const rootRef = useRef<HTMLSpanElement>(null);
  const tooltipRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [side, setSide] = useState<"top" | "bottom">("bottom");
  const [style, setStyle] = useState<FloatingTooltipStyle | null>(null);

  useEffect(() => {
    if (!open) return;
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [open]);

  useLayoutEffect(() => {
    if (!open || !content) return;

    function update() {
      const triggerRect = rootRef.current?.getBoundingClientRect();
      const tooltipHeight = tooltipRef.current?.offsetHeight ?? 0;
      const tooltipWidth = tooltipRef.current?.offsetWidth ?? 0;
      if (!triggerRect) return;

      const viewportHeight = window.innerHeight;
      const viewportWidth = window.innerWidth;
      const spaceAbove = triggerRect.top;
      const spaceBelow = viewportHeight - triggerRect.bottom;
      const gap = 10;
      const openUpwards = !(spaceAbove < tooltipHeight + gap && spaceBelow > spaceAbove);
      const availableSpace = Math.max(120, (openUpwards ? spaceAbove : spaceBelow) - gap);
      const panelWidth = Math.min(
        viewportWidth - gap * 2,
        Math.max(220, Math.min(tooltipWidth || 256, 320)),
      );
      const left = Math.max(gap, Math.min(triggerRect.left, viewportWidth - panelWidth - gap));
      const top = openUpwards
        ? Math.max(gap, triggerRect.top - tooltipHeight - gap)
        : triggerRect.bottom + gap;

      setSide(openUpwards ? "top" : "bottom");
      setStyle({
        top,
        left,
        minWidth: Math.min(triggerRect.width, panelWidth),
        maxWidth: panelWidth,
        maxHeight: availableSpace,
      });
    }

    update();
    window.addEventListener("resize", update);
    window.addEventListener("scroll", update, true);
    return () => {
      window.removeEventListener("resize", update);
      window.removeEventListener("scroll", update, true);
    };
  }, [open]);

  return (
    <span
      ref={rootRef}
      className={cn("inline-flex", className)}
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
      onFocus={() => setOpen(true)}
      onBlur={() => setOpen(false)}
      aria-describedby={open ? tooltipId : undefined}
    >
      {children}
      {open && content
        && createPortal(
            <div
              ref={tooltipRef}
              id={tooltipId}
              role="tooltip"
              className={cn(
                "app-select-panel z-60 px-3 py-2 text-left text-xs leading-5 text-muted-foreground",
                side === "top" ? "origin-bottom" : "origin-top",
              )}
              style={
                style
                  ? {
                      position: "fixed",
                      zIndex: 110,
                      top: style.top,
                      left: style.left,
                      minWidth: style.minWidth,
                      maxWidth: style.maxWidth,
                      maxHeight: style.maxHeight,
                    }
                  : undefined
              }
            >
              {content}
            </div>,
            document.body,
          )
        }
    </span>
  );
}
