import { CheckCircle2, X, XCircle } from "lucide-react";
import { createPortal } from "react-dom";
import { useEffect, useState, useSyncExternalStore } from "react";

import { cn } from "@/lib/utils";
import { getToastSnapshot, subscribeToast } from "@/lib/toast-store";

export { showToast } from "@/lib/toast-store";

export function Toast({
  title,
  body,
  tone,
  duration = 5000,
}: {
  title: string;
  body: string;
  tone: "success" | "error";
  duration?: number;
}) {
  const [visible, setVisible] = useState(true);
  const [exiting, setExiting] = useState(false);

  useEffect(() => {
    setVisible(true);
    setExiting(false);
    const exitTimer = setTimeout(() => setExiting(true), duration - 300);
    const hideTimer = setTimeout(() => setVisible(false), duration);
    return () => {
      clearTimeout(exitTimer);
      clearTimeout(hideTimer);
    };
  }, [duration]);

  if (!visible) return null;

  const content = (
    <div
      className={cn(
        "fixed bottom-5 right-5 z-50 flex w-80 items-start gap-3 rounded-xl border bg-card px-4 py-3 shadow-lg transition-all duration-300",
        exiting ? "translate-y-2 opacity-0" : "translate-y-0 opacity-100",
        tone === "success" ? "border-primary/20" : "border-red-500/25",
      )}
    >
      {tone === "success" ? (
        <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-green-600 dark:text-green-500/70" />
      ) : (
        <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600 dark:text-red-400/70" />
      )}
      <div className="min-w-0 flex-1">
        <p className="text-sm font-semibold text-foreground">{title}</p>
        <p className="mt-0.5 text-xs leading-5 text-muted-foreground">{body}</p>
      </div>
      <button
        type="button"
        aria-label="Dismiss"
        onClick={() => setVisible(false)}
        className="mt-0.5 shrink-0 text-muted-foreground hover:text-foreground"
      >
        <X className="h-3.5 w-3.5" />
      </button>
    </div>
  );

  return createPortal(content, document.body);
}

export function GlobalToast() {
  const entry = useSyncExternalStore(subscribeToast, getToastSnapshot, () => null);
  if (!entry) return null;
  return (
    <Toast
      key={entry.id}
      title={entry.config.title}
      body={entry.config.body}
      tone={entry.config.tone}
      duration={entry.config.duration}
    />
  );
}
