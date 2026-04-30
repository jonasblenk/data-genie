import { Outlet, createFileRoute } from "@tanstack/react-router";

import { NotFoundPage } from "@/src/features/not-found/not-found-page";

export const Route = createFileRoute("/(app)/settings")({
  component: SettingsLayoutRoute,
  notFoundComponent: NotFoundRoute,
});

function SettingsLayoutRoute() {
  return <Outlet />;
}

function NotFoundRoute() {
  return <NotFoundPage />;
}
