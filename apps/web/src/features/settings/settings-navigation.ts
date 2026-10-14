import { Cable, type LucideIcon } from "lucide-react";

import type { Dictionary } from "@/lib/i18n";

import type { SettingsTabId } from "./types";

export type SettingsNavigationItem = {
  id: SettingsTabId;
  to: string;
  label: string;
  icon: LucideIcon;
};

export function getSettingsNavigationItems(
  dict: Dictionary,
): SettingsNavigationItem[] {
  return [
    {
      id: "preferences",
      to: "/settings/preferences",
      label: dict.settings.tabs.preferences,
      icon: Cable,
    },
  ];
}
