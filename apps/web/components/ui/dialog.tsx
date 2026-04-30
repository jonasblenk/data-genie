import { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export function DialogShell({
  open,
  onClose,
  title,
  description,
  wide = false,
  footer,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description: string;
  wide?: boolean;
  footer?: React.ReactNode;
  children: React.ReactNode;
}) {
  const titleId = useId();
  const descriptionId = useId();

  useEffect(() => {
    if (!open) {
      return undefined;
    }

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };

    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", handleKeyDown);

    return () => {
      document.body.style.overflow = "";
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [open, onClose]);

  if (!open) {
    return null;
  }

  if (typeof document === "undefined") {
    return null;
  }

  return createPortal(
    <div className="app-dialog-backdrop" role="presentation" onClick={onClose}>
      <div
        aria-describedby={descriptionId}
        aria-labelledby={titleId}
        aria-modal="true"
        className={cn("app-dialog-panel", wide && "max-w-6xl")}
        role="dialog"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex shrink-0 items-start gap-4 border-b border-border/60 px-5 py-4 sm:px-6">
          <div className="space-y-1">
            <h2 id={titleId} className="text-lg font-semibold tracking-tight text-foreground">
              {title}
            </h2>
            <p id={descriptionId} className="text-sm leading-6 text-muted-foreground">
              {description}
            </p>
          </div>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto p-5 sm:p-6">{children}</div>
        {footer && (
          <div className="shrink-0 border-t border-border/60 px-5 py-4 sm:px-6">{footer}</div>
        )}
      </div>
    </div>
    ,
    document.body,
  );
}

export function ConfirmationDialog({
  open,
  onClose,
  onConfirm,
  title,
  description,
  cancelLabel,
  confirmLabel,
  confirmBusyLabel,
  tone = "danger",
}: {
  open: boolean;
  onClose: () => void;
  onConfirm: () => Promise<void> | void;
  title: string;
  description: string;
  cancelLabel: string;
  confirmLabel: string;
  confirmBusyLabel?: string;
  tone?: "default" | "danger";
}) {
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    if (!open) {
      setIsSubmitting(false);
    }
  }, [open]);

  async function handleConfirm() {
    setIsSubmitting(true);

    try {
      await onConfirm();
      onClose();
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <DialogShell
      open={open}
      onClose={isSubmitting ? () => undefined : onClose}
      title={title}
      description={description}
      footer={
        <div className="flex justify-end gap-3">
          <Button type="button" variant="outline" disabled={isSubmitting} onClick={onClose}>
            {cancelLabel}
          </Button>
          <Button
            type="button"
            disabled={isSubmitting}
            className={cn(
              tone === "danger" &&
                "border-[hsl(28_88%_54%/0.32)] bg-[hsl(28_88%_54%/0.12)] text-[hsl(28_88%_46%)] shadow-none hover:border-[hsl(28_88%_54%/0.45)] hover:bg-[hsl(28_88%_54%/0.18)] dark:border-[hsl(28_88%_62%/0.24)] dark:bg-[hsl(28_88%_62%/0.1)] dark:text-[hsl(28_92%_72%)] dark:hover:border-[hsl(28_88%_62%/0.34)] dark:hover:bg-[hsl(28_88%_62%/0.16)]",
            )}
            onClick={() => void handleConfirm()}
          >
            {isSubmitting ? confirmBusyLabel ?? confirmLabel : confirmLabel}
          </Button>
        </div>
      }
    >
      {null}
    </DialogShell>
  );
}

export function TextInputDialog({
  open,
  onClose,
  onSubmit,
  title,
  description,
  label,
  initialValue,
  placeholder,
  cancelLabel,
  submitLabel,
  submitBusyLabel,
}: {
  open: boolean;
  onClose: () => void;
  onSubmit: (value: string) => Promise<void> | void;
  title: string;
  description: string;
  label: string;
  initialValue: string;
  placeholder?: string;
  cancelLabel: string;
  submitLabel: string;
  submitBusyLabel?: string;
}) {
  const inputId = useId();
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [value, setValue] = useState(initialValue);
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    if (!open) {
      return;
    }

    setValue(initialValue);
    window.setTimeout(() => {
      inputRef.current?.focus();
      inputRef.current?.select();
    }, 0);
  }, [initialValue, open]);

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const normalizedValue = value?.trim();
    if (!normalizedValue) {
      return;
    }

    setIsSubmitting(true);

    try {
      await onSubmit(normalizedValue);
      onClose();
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <DialogShell
      open={open}
      onClose={isSubmitting ? () => undefined : onClose}
      title={title}
      description={description}
      footer={
        <div className="flex justify-end gap-3">
          <Button type="button" variant="outline" disabled={isSubmitting} onClick={onClose}>
            {cancelLabel}
          </Button>
          <Button type="submit" form={inputId} disabled={isSubmitting || !value.trim()}>
            {isSubmitting ? submitBusyLabel ?? submitLabel : submitLabel}
          </Button>
        </div>
      }
    >
      <form id={inputId} className="space-y-2" onSubmit={(event) => void handleSubmit(event)}>
        <label className="space-y-2 text-sm font-medium text-foreground" htmlFor={inputId}>
          <span>{label}</span>
          <input
            id={inputId}
            ref={inputRef}
            className="flex h-11 w-full rounded-xl border border-border/70 bg-background px-3 text-sm text-foreground shadow-sm outline-none transition focus:border-ring focus:ring-2 focus:ring-ring/20"
            disabled={isSubmitting}
            placeholder={placeholder}
            value={value}
            onChange={(event) => setValue(event.target.value)}
          />
        </label>
      </form>
    </DialogShell>
  );
}
