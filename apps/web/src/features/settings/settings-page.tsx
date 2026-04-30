import { TabButton } from "@/components/tab-button";
import { getDictionary, type Locale } from "@/lib/i18n";
import { getSettingsNavigationItems } from "./settings-navigation";
import { SettingsIntegrationsTab } from "./tabs/settings-integrations-tab";
import type { SettingsTabId } from "./types";

export type { SettingsTabId } from "./types";

export function SettingsPage({
  locale,
  activeTab,
}: {
  locale: Locale;
  activeTab: SettingsTabId;
}) {
  const dict = getDictionary(locale);
  const navigationItems = getSettingsNavigationItems(dict);

  return (
    <div className="flex h-full flex-col">
      {/* Full-width tab bar */}
      <div className="shrink-0">
        <div className="mx-auto w-full max-w-5xl px-4 sm:px-6 lg:px-8">
          <div className="app-tab-list">
            {navigationItems.map((item) => (
              <TabButton
                key={item.id}
                active={activeTab === item.id}
                icon={item.icon}
                label={item.label}
                to={item.to}
              />
            ))}
          </div>
        </div>
      </div>

      {/* Scrollable content */}
      <div className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden">
        <main className="mx-auto w-full max-w-5xl px-4 py-4 sm:px-6 lg:px-8">
          <div className="space-y-4">
            {activeTab === "integrations" ? (
              <SettingsIntegrationsTab dict={dict} />
            ) : null}
          </div>
        </main>
      </div>
    </div>
  );
}
