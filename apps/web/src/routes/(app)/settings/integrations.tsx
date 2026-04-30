import { createFileRoute } from "@tanstack/react-router";

import { SettingsTabRoute } from "@/src/features/settings/settings-tab-route";

export const Route = createFileRoute("/(app)/settings/integrations")({
  component: () => <SettingsTabRoute activeTab="integrations" />,
});
