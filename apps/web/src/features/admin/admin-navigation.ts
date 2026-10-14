import {
  Bot,
  Cable,
  CloudSync,
  FileText,
  Gauge,
  VectorSquare,
  Users,
  type LucideIcon,
} from "lucide-react";

import type { Dictionary } from "@/lib/i18n";

import type { AdminTabId } from "./types";

export type AdminNavigationItem = {
  id: AdminTabId;
  to: string;
  label: string;
  icon: LucideIcon;
};

export function getAdminNavigationItems(
  dict: Dictionary,
): AdminNavigationItem[] {
  return [
    {
      id: "status",
      to: "/admin",
      label: dict.connectorsPage.tabs.status,
      icon: Gauge,
    },
    {
      id: "providers",
      to: "/admin/providers",
      label: dict.connectorsPage.tabs.providers,
      icon: Bot,
    },
    {
      id: "users",
      to: "/admin/users",
      label: dict.connectorsPage.tabs.users,
      icon: Users,
    },
  ];
}
