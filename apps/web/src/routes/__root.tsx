import { Outlet, createRootRoute, type ErrorComponentProps } from "@tanstack/react-router";

import { ThemeProvider } from "@/components/theme-provider";
import { NotFoundPage } from "@/src/features/not-found/not-found-page";

export const Route = createRootRoute({
  component: () => (<ThemeProvider><Outlet /></ThemeProvider>),
  errorComponent: ({ error }: ErrorComponentProps) => <FullScreenMessage title="Something went wrong." body={errorMessage(error)} />,
  notFoundComponent: () => <NotFoundPage />,
});



function FullScreenMessage({
  title,
  body,
  action,
}: {
  title: string;
  body: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex min-h-screen items-center justify-center px-4 py-10">
      <section className="app-shell-card w-full max-w-xl p-6 sm:p-8">
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">{title}</h1>
        <p className="mt-3 text-sm leading-7 text-muted-foreground">{body}</p>
        {action ? <div className="mt-6">{action}</div> : null}
      </section>
    </div>
  );
}

function errorMessage(error: unknown): string {
  if (error instanceof Error && error.message.trim().length > 0) {
    return error.message;
  }

  if (typeof error === "string" && error.trim().length > 0) {
    return error;
  }

  return "An unexpected router error occurred.";
}
