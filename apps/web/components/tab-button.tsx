import { Link } from "@tanstack/react-router";
import type { LucideIcon } from "lucide-react";

import { cn } from "@/lib/utils";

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
