import { Cable, type LucideIcon } from "lucide-react";

import type { Dictionary } from "@/lib/i18n";

import type { SettingsTabId } from "./types";

export type SettingsNavigationItem = {
  id: SettingsTabId;
  to: string;
  label: string;
  icon: LucideIcon;
};

export function getSettingsNavigationItems(dict: Dictionary): SettingsNavigationItem[] {
  return [
    {
      id: "integrations",
      to: "/settings/integrations",
      label: dict.settings.tabs.integrations,
      icon: Cable,
    },
  ];
}
