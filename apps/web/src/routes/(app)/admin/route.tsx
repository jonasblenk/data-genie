import { Outlet, createFileRoute } from "@tanstack/react-router";

import { NotFoundPage } from "@/src/features/not-found/not-found-page";

export const Route = createFileRoute("/(app)/admin")({
  component: AdminLayoutRoute,
  notFoundComponent: AdminNotFoundRoute,
});

function AdminLayoutRoute() {
  return <Outlet />;
}

function AdminNotFoundRoute() {
  return <NotFoundPage />;
}
