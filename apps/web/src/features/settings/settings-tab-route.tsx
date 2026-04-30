import { useCurrentLocale } from "@/lib/i18n";

import { SettingsPage } from "./settings-page";
import type { SettingsTabId } from "./types";

export function SettingsTabRoute({ activeTab }: { activeTab: SettingsTabId }) {
  const locale = useCurrentLocale();
  return <SettingsPage locale={locale} activeTab={activeTab} />;
}
