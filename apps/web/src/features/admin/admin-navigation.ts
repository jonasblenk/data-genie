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

export function getAdminNavigationItems(dict: Dictionary): AdminNavigationItem[] {
  return [
    {
      id: "status",
      to: "/admin",
      label: dict.connectorsPage.tabs.status,
      icon: Gauge,
    },
    {
      id: "connectors",
      to: "/admin/connectors",
      label: dict.connectorsPage.tabs.connectors,
      icon: Cable,
    },
    {
      id: "synchronization",
      to: "/admin/synchronization",
      label: dict.connectorsPage.tabs.sync,
      icon: CloudSync,
    },
    {
      id: "providers",
      to: "/admin/providers",
      label: dict.connectorsPage.tabs.providers,
      icon: Bot,
    },
    {
      id: "embeddings",
      to: "/admin/embeddings",
      label: dict.connectorsPage.tabs.embeddings,
      icon: VectorSquare,
    },
    {
      id: "documents",
      to: "/admin/documents",
      label: dict.connectorsPage.tabs.documents,
      icon: FileText,
    },
    {
      id: "users",
      to: "/admin/users",
      label: dict.connectorsPage.tabs.users,
      icon: Users,
    },
  ];
}
