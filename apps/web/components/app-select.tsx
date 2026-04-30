import { Check, ChevronDown, CircleHelp } from "lucide-react";
import { createPortal } from "react-dom";
import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";

import { cn } from "@/lib/utils";
import { FieldLabel } from "@/components/field-label";

type AppSelectOption = {
  description?: string;
  label: string;
  value: string;
};

type AppMultiSelectSpecialOption = {
  id: string;
  label: string;
  active: boolean;
  onSelect: () => void;
};

type FloatingPanelStyle = {
  top: number;
  left: number;
  minWidth: number;
  maxWidth: number;
  maxHeight: number;
};

export function AppSelect({
  name,
  value,
  ariaLabel,
  options,
  triggerLabel,
  placeholder,
  leadingIcon,
  onChange,
  size = "default",
  label,
  hint,
  className,
  disabled = false,
}: {
  name: string;
  value: string;
  ariaLabel: string;
  options: ReadonlyArray<AppSelectOption>;
  triggerLabel?: string;
  placeholder?: string;
  leadingIcon?: ReactNode;
  onChange?: (value: string) => void;
  size?: "default" | "compact" | "large";
  /** Optional label shown above the select using FieldLabel */
  label?: string;
  /** Optional tooltip shown on the label's help icon */
  hint?: string;
  className?: string;
  disabled?: boolean;
}) {
  const tooltipId = useId();
  const rootRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const tooltipRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [selectedValue, setSelectedValue] = useState(value);
  const [panelSide, setPanelSide] = useState<"top" | "bottom">("bottom");
  const [panelStyle, setPanelStyle] = useState<FloatingPanelStyle | null>(null);
  const [tooltipOption, setTooltipOption] = useState<AppSelectOption | null>(null);
  const [tooltipStyle, setTooltipStyle] = useState<FloatingPanelStyle | null>(null);

  useEffect(() => {
    setSelectedValue(value);
  }, [value]);

  useEffect(() => {
    function handlePointerDown(event: MouseEvent) {
      const target = event.target as Node;
      if (
        !rootRef.current?.contains(target) &&
        !panelRef.current?.contains(target) &&
        !tooltipRef.current?.contains(target)
      ) {
        setOpen(false);
        setTooltipOption(null);
      }
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
        setTooltipOption(null);
      }
    }

    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);

    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, []);

  useLayoutEffect(() => {
    if (!open) {
      return;
    }

    function updatePanelPosition() {
      const triggerRect = rootRef.current?.getBoundingClientRect();
      const panelHeight = panelRef.current?.offsetHeight ?? 0;
      if (!triggerRect) {
        return;
      }

      const viewportHeight = window.innerHeight;
      const viewportWidth = window.innerWidth;
      const spaceAbove = triggerRect.top;
      const spaceBelow = viewportHeight - triggerRect.bottom;
      const gap = 10;
      const openUpwards = spaceBelow < panelHeight + gap + 100 && spaceAbove > spaceBelow;
      const availableSpace = Math.max(160, (openUpwards ? spaceAbove : spaceBelow) - gap);
      const panelWidth = Math.min(
        viewportWidth - gap * 2,
        Math.max(triggerRect.width, panelRef.current?.offsetWidth ?? triggerRect.width),
      );
      const left = Math.max(gap, Math.min(triggerRect.left, viewportWidth - panelWidth - gap));
      const top = openUpwards
        ? Math.max(gap, triggerRect.top - panelHeight - gap)
        : triggerRect.bottom + gap;

      setPanelSide(openUpwards ? "top" : "bottom");
      setPanelStyle({
        top,
        left,
        minWidth: triggerRect.width,
        maxWidth: viewportWidth - gap * 2,
        maxHeight: availableSpace,
      });
    }

    updatePanelPosition();
    window.addEventListener("resize", updatePanelPosition);
    window.addEventListener("scroll", updatePanelPosition, true);

    return () => {
      window.removeEventListener("resize", updatePanelPosition);
      window.removeEventListener("scroll", updatePanelPosition, true);
    };
  }, [open, options.length]);

  useLayoutEffect(() => {
    if (!open || !tooltipOption) {
      return;
    }

    function updateTooltipPosition() {
      const helpTrigger = panelRef.current?.querySelector<HTMLElement>(
        `[data-option-tooltip-trigger="${tooltipOption?.value}"]`,
      );
      const tooltipHeight = tooltipRef.current?.offsetHeight ?? 0;
      const tooltipWidth = tooltipRef.current?.offsetWidth ?? 0;
      if (!helpTrigger) {
        return;
      }

      const triggerRect = helpTrigger.getBoundingClientRect();
      const viewportHeight = window.innerHeight;
      const viewportWidth = window.innerWidth;
      const spaceAbove = triggerRect.top;
      const spaceBelow = viewportHeight - triggerRect.bottom;
      const gap = 10;
      const openUpwards = spaceBelow < tooltipHeight + gap + 100 && spaceAbove > spaceBelow;
      const availableSpace = Math.max(120, (openUpwards ? spaceAbove : spaceBelow) - gap);
      const panelWidth = Math.min(
        viewportWidth - gap * 2,
        Math.max(220, Math.min(tooltipWidth || 256, 320)),
      );
      const left = Math.max(gap, Math.min(triggerRect.left, viewportWidth - panelWidth - gap));
      const top = openUpwards
        ? Math.max(gap, triggerRect.top - tooltipHeight - gap)
        : triggerRect.bottom + gap;

      setTooltipStyle({
        top,
        left,
        minWidth: Math.min(triggerRect.width, panelWidth),
        maxWidth: panelWidth,
        maxHeight: availableSpace,
      });
    }

    updateTooltipPosition();
    window.addEventListener("resize", updateTooltipPosition);
    window.addEventListener("scroll", updateTooltipPosition, true);

    return () => {
      window.removeEventListener("resize", updateTooltipPosition);
      window.removeEventListener("scroll", updateTooltipPosition, true);
    };
  }, [open, tooltipOption]);

  const selectId = useId();
  const selectedOption = options.find((option) => option.value === selectedValue) ?? options[0];
  const compact = size === "compact";
  const large = size === "large";
  const resolvedLabel = triggerLabel ?? selectedOption?.label ?? placeholder ?? "";

  const triggerContent = (
    <>
      <input type="hidden" name={name} value={selectedOption?.value ?? value ?? ""} />
      <button
        id={label ? selectId : undefined}
        type="button"
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-disabled={disabled}
        disabled={disabled}
        className={cn(
          "app-select-shell w-full",
          compact ? "h-8 rounded-md px-2.5" : large ? "h-12" : "h-10",
          disabled && "cursor-not-allowed opacity-60 hover:bg-background/80",
        )}
        onClick={() => {
          if (disabled) {
            return;
          }
          setOpen((current) => !current);
        }}
      >
        <span className="flex min-w-0 items-center gap-2">
          {leadingIcon ? (
            <>
              <span className="flex h-4 w-4 shrink-0 items-center justify-center text-muted-foreground">
                {leadingIcon}
              </span>
              <span className="h-4 w-px shrink-0 bg-border/70" aria-hidden="true" />
            </>
          ) : null}
          <span className="app-select-label">{resolvedLabel}</span>
        </span>
        <ChevronDown
          className={cn(
            "h-3 w-3 shrink-0 text-muted-foreground/60 transition-transform duration-150",
            open && "rotate-180",
          )}
          aria-hidden="true"
        />
      </button>

      {open ? (
        createPortal(
          <div
            ref={panelRef}
            role="listbox"
            aria-label={ariaLabel}
            className={cn("app-select-panel", panelSide === "top" ? "origin-bottom" : "origin-top")}
              style={
                panelStyle
                  ? {
                      position: "fixed",
                      zIndex: 100,
                      top: panelStyle.top,
                      left: panelStyle.left,
                      minWidth: panelStyle.minWidth,
                      maxWidth: panelStyle.maxWidth,
                      maxHeight: panelStyle.maxHeight,
                  }
                : undefined
            }
          >
            {options.map((option) => {
              const active = option.value === selectedOption?.value;

              return (
                <button
                  key={option.value}
                  type="button"
                  role="option"
                  aria-selected={active}
                  className="app-select-option"
                  onClick={() => {
                    setSelectedValue(option.value);
                    onChange?.(option.value);
                    setTooltipOption(null);
                    setOpen(false);
                  }}
                >
                  <span className="flex h-4 w-4 items-center justify-center text-primary">
                    {active ? <Check className="h-3.5 w-3.5" /> : null}
                  </span>
                  <span className="flex min-w-0 items-center gap-2">
                    <span className="min-w-0 truncate">{option.label}</span>
                    {option.description ? (
                      <span
                        data-option-tooltip-trigger={option.value}
                        role="button"
                        tabIndex={0}
                        aria-label={option.description}
                        aria-describedby={tooltipOption?.value === option.value ? tooltipId : undefined}
                        className="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full text-muted-foreground/70 outline-none transition-colors hover:text-foreground focus-visible:text-foreground"
                        onClick={(event) => event.stopPropagation()}
                        onMouseEnter={() => setTooltipOption(option)}
                        onMouseLeave={() => setTooltipOption((current) => (current?.value === option.value ? null : current))}
                        onFocus={() => setTooltipOption(option)}
                        onBlur={() => setTooltipOption((current) => (current?.value === option.value ? null : current))}
                      >
                        <CircleHelp className="h-3.5 w-3.5" aria-hidden="true" />
                      </span>
                    ) : null}
                  </span>
                </button>
              );
            })}
          </div>,
          document.body,
        )
      ) : null}
      {open && tooltipOption?.description
        ? createPortal(
            <div
              ref={tooltipRef}
              id={tooltipId}
              role="tooltip"
              className="app-select-panel z-60 px-3 py-2 text-left text-xs leading-5 text-muted-foreground"
              style={
                tooltipStyle
                  ? {
                      position: "fixed",
                      zIndex: 110,
                      top: tooltipStyle.top,
                      left: tooltipStyle.left,
                      minWidth: tooltipStyle.minWidth,
                      maxWidth: tooltipStyle.maxWidth,
                      maxHeight: tooltipStyle.maxHeight,
                    }
                  : undefined
              }
            >
              {tooltipOption.description}
            </div>,
            document.body,
          )
        : null}
    </>
  );

  if (label) {
    return (
      <div className={cn("space-y-2", className)}>
        <FieldLabel htmlFor={selectId} hint={hint}>
          {label}
        </FieldLabel>
        <div ref={rootRef} className={cn("relative", compact ? "max-w-full" : "w-full")}>
          {triggerContent}
        </div>
      </div>
    );
  }

  return (
    <div ref={rootRef} className={cn("relative", compact ? "max-w-full" : "w-full", className)}>
      {triggerContent}
    </div>
  );
}

export function AppMultiSelect({
  name,
  values,
  summaryLabel,
  ariaLabel,
  options,
  specialOptions = [],
  leadingIcon,
  onChange,
  size = "default",
  className,
}: {
  name: string;
  values: string[];
  summaryLabel: string;
  ariaLabel: string;
  options: ReadonlyArray<AppSelectOption>;
  specialOptions?: AppMultiSelectSpecialOption[];
  leadingIcon?: ReactNode;
  onChange?: (values: string[]) => void;
  size?: "default" | "compact" | "large";
  className?: string;
}) {
  const rootRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [selectedValues, setSelectedValues] = useState(values);
  const [panelSide, setPanelSide] = useState<"top" | "bottom">("bottom");
  const [panelStyle, setPanelStyle] = useState<FloatingPanelStyle | null>(null);

  useEffect(() => {
    setSelectedValues(values);
  }, [values]);

  useEffect(() => {
    function handlePointerDown(event: MouseEvent) {
      const target = event.target as Node;
      if (!rootRef.current?.contains(target) && !panelRef.current?.contains(target)) {
        setOpen(false);
      }
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
      }
    }

    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);

    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, []);

  useLayoutEffect(() => {
    if (!open) {
      return;
    }

    function updatePanelPosition() {
      const triggerRect = rootRef.current?.getBoundingClientRect();
      const panelHeight = panelRef.current?.offsetHeight ?? 0;
      if (!triggerRect) {
        return;
      }

      const viewportHeight = window.innerHeight;
      const viewportWidth = window.innerWidth;
      const spaceAbove = triggerRect.top;
      const spaceBelow = viewportHeight - triggerRect.bottom;
      const gap = 10;
      const openUpwards = spaceBelow < panelHeight + gap && spaceAbove > spaceBelow;
      const availableSpace = Math.max(160, (openUpwards ? spaceAbove : spaceBelow) - gap);
      const panelWidth = Math.min(
        viewportWidth - gap * 2,
        Math.max(triggerRect.width, panelRef.current?.offsetWidth ?? triggerRect.width),
      );
      const left = Math.max(gap, Math.min(triggerRect.left, viewportWidth - panelWidth - gap));
      const top = openUpwards
        ? Math.max(gap, triggerRect.top - panelHeight - gap)
        : triggerRect.bottom + gap;

      setPanelSide(openUpwards ? "top" : "bottom");
      setPanelStyle({
        top,
        left,
        minWidth: triggerRect.width,
        maxWidth: viewportWidth - gap * 2,
        maxHeight: availableSpace,
      });
    }

    updatePanelPosition();
    window.addEventListener("resize", updatePanelPosition);
    window.addEventListener("scroll", updatePanelPosition, true);

    return () => {
      window.removeEventListener("resize", updatePanelPosition);
      window.removeEventListener("scroll", updatePanelPosition, true);
    };
  }, [open, options.length, specialOptions.length]);

  const compact = size === "compact";
  const large = size === "large";

  function updateSelection(nextValues: string[]) {
    setSelectedValues(nextValues);
    onChange?.(nextValues);
  }

  return (
    <div ref={rootRef} className={cn("relative", compact ? "max-w-full" : "w-full", className)}>
      {selectedValues.map((selectedValue) => (
        <input key={selectedValue} type="hidden" name={name} value={selectedValue} />
      ))}
      <button
        type="button"
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        className={cn(
          "app-select-shell w-full",
          compact ? "h-8 rounded-md px-2.5" : large ? "h-12 rounded-xl" : "h-10 rounded-xl",
        )}
        onClick={() => setOpen((current) => !current)}
      >
        <span className="flex min-w-0 items-center gap-2">
          {leadingIcon ? (
            <>
              <span className="flex h-4 w-4 shrink-0 items-center justify-center text-muted-foreground">
                {leadingIcon}
              </span>
              <span className="h-4 w-px shrink-0 bg-border/70" aria-hidden="true" />
            </>
          ) : null}
          <span className="app-select-label">{summaryLabel}</span>
        </span>
        <ChevronDown
          className={cn(
            "h-3 w-3 shrink-0 text-muted-foreground/60 transition-transform duration-150",
            open && "rotate-180",
          )}
          aria-hidden="true"
        />
      </button>

      {open ? (
        createPortal(
          <div
            ref={panelRef}
            role="listbox"
            aria-label={ariaLabel}
            aria-multiselectable="true"
            className={cn("app-select-panel", panelSide === "top" ? "origin-bottom" : "origin-top")}
            style={
              panelStyle
                ? {
                    position: "fixed",
                    top: panelStyle.top,
                    left: panelStyle.left,
                    minWidth: panelStyle.minWidth,
                    maxWidth: panelStyle.maxWidth,
                    maxHeight: panelStyle.maxHeight,
                  }
                : undefined
            }
          >
            {specialOptions.map((option) => (
              <button
                key={option.id}
                type="button"
                role="option"
                aria-selected={option.active}
                className="app-select-option"
                onClick={option.onSelect}
              >
                <span className="flex h-4 w-4 items-center justify-center text-primary">
                  {option.active ? <Check className="h-3.5 w-3.5" /> : null}
                </span>
                <span className="min-w-0 truncate">{option.label}</span>
              </button>
            ))}

            {specialOptions.length > 0 ? <div className="app-select-divider" aria-hidden="true" /> : null}

            {options.map((option) => {
              const active = selectedValues.includes(option.value);

              return (
                <button
                  key={option.value}
                  type="button"
                  role="option"
                  aria-selected={active}
                  className="app-select-option"
                  onClick={() => {
                    const nextSelection = active
                      ? selectedValues.filter((entry) => entry !== option.value)
                      : options
                          .filter((entry) => selectedValues.includes(entry.value) || entry.value === option.value)
                          .map((entry) => entry.value);

                    updateSelection(nextSelection);
                  }}
                >
                  <span className="flex h-4 w-4 items-center justify-center text-primary">
                    {active ? <Check className="h-3.5 w-3.5" /> : null}
                  </span>
                  <span className="min-w-0 truncate">{option.label}</span>
                </button>
              );
            })}
          </div>,
          document.body,
        )
      ) : null}
    </div>
  );
}
