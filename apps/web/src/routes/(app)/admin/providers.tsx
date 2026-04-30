import { createFileRoute } from "@tanstack/react-router";

import { AdminTabRoute } from "@/src/features/admin/admin-tab-route";

export const Route = createFileRoute("/(app)/admin/providers")({
  component: () => <AdminTabRoute activeTab="providers" />,
});
