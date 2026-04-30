import { CheckCircle2, X, XCircle } from "lucide-react";
import { createPortal } from "react-dom";
import { Link } from "@tanstack/react-router";
import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { useEffect, useState } from "react";

import { cn } from "@/lib/utils";

import type { AdminTabId } from "./types";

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
  // reset when content changes
  }, [title, body, tone]);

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

export function TabButton({
  active,
  icon: Icon,
  label,
  to,
  dot,
}: {
  active: boolean;
  icon: LucideIcon;
  label: string;
  to: string;
  dot?: "warning" | "error" | null;
}) {
  return (
    <Link to={to} className={cn("app-tab-button", active && "app-tab-button--active", "gap-2")}>
      <Icon className={cn("h-4 w-4 shrink-0", active && "text-primary")} />
      {label}
      {dot ? (
        <span
          className={cn(
            "ml-0.5 h-1.5 w-1.5 shrink-0 rounded-full",
            dot === "warning" && "bg-amber-500",
            dot === "error" && "bg-red-500",
          )}
          aria-hidden="true"
        />
      ) : null}
    </Link>
  );
}

export function getAdminTabHref(activeTab: AdminTabId) {
  if (activeTab === "status") {
    return "/admin";
  }
  if (activeTab === "connectors") {
    return "/admin/connectors";
  }
  if (activeTab === "synchronization") {
    return "/admin/synchronization";
  }
  if (activeTab === "embeddings") {
    return "/admin/embeddings";
  }
  if (activeTab === "users") {
    return "/admin/users";
  }
  if (activeTab === "documents") {
    return "/admin/documents";
  }
  return "/admin/providers";
}

export function DataTable({
  headers,
  children,
}: {
  headers: string[];
  children: ReactNode;
}) {
  return (
    <div className="app-table-shell">
      <table className="app-table">
        <thead>
          <tr>
            {headers.map((header) => (
              <th key={header}>{header}</th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export function DataCell({
  children,
  className,
}: {
  children: ReactNode;
  className?: string;
}) {
  return <td className={cn("text-sm text-muted-foreground", className)}>{children}</td>;
}

export function EmptyStateCard({
  body,
  compact = false,
}: {
  body: string;
  compact?: boolean;
}) {
  return (
    <div
      className={cn(
        "app-subtle-card border-dashed text-sm leading-6 text-muted-foreground",
        compact ? "p-4" : "p-6",
      )}
    >
      {body}
    </div>
  );
}

export function StatusTile({
  icon: Icon,
  label,
  value,
}: {
  icon: LucideIcon;
  label: string;
  value: string;
}) {
  return (
    <div className="app-subtle-card flex items-start gap-2.5 p-3.5">
      <Icon className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
      <div className="min-w-0">
        <p className="app-kicker">{label}</p>
        <p className="mt-1 truncate text-sm font-semibold text-foreground">{value}</p>
      </div>
    </div>
  );
}
