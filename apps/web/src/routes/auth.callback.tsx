import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { LoaderCircle } from "lucide-react";
import { useEffect, useState } from "react";

import { clearOidcSignInState, finishOidcSignIn } from "@/lib/auth";
import { getApiBaseUrl, getSessionSummary } from "@/lib/api";
import { useCurrentDictionary } from "@/lib/i18n";
import { readSearchString } from "@/lib/route-search";

export const Route = createFileRoute("/auth/callback")({
  validateSearch: (search: Record<string, unknown>) => ({
    code: readSearchString(search, "code"),
    state: readSearchString(search, "state"),
    error: readSearchString(search, "error"),
  }),
  component: OidcCallbackPage,
});

function OidcCallbackPage() {
  const navigate = useNavigate();
  const search = Route.useSearch();
  const dictionary = useCurrentDictionary();
  const [errorMessage, setErrorMessage] = useState<string | null>(
    search.error ? `Google sign-in failed: ${search.error}` : null,
  );
  useEffect(() => {
    if (search.error) {
      clearOidcSignInState();
      return;
    }

    if (!search.code || !search.state) {
      return;
    }

    let cancelled = false;

    void (async () => {
      try {
        const session = await getSessionSummary();
        if (!session.provider.issuerUrl || !session.provider.clientId) {
          throw new Error("Google SSO provider metadata is not available.");
        }

        const redirectPath = await finishOidcSignIn({
          apiBaseUrl: getApiBaseUrl(),
          code: search.code,
          state: search.state,
        });
        if (!cancelled) {
          void navigate({ to: redirectPath as never });
        }
      } catch (error) {
        if (!cancelled) {
          setErrorMessage(
            error instanceof Error
              ? error.message
              : "Google sign-in could not be completed.",
          );
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [navigate, search.code, search.error, search.state]);

  return (
    <main className="flex min-h-screen items-center justify-center px-4 py-10">
      <section className="app-shell-card w-full max-w-xl p-6 sm:p-8">
        {errorMessage ? (
          <>
            <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
              {dictionary.common.sidebar.oidcCallbackErrorTitle}
            </h1>
            <p className="mt-3 text-sm leading-7 text-muted-foreground">
              {errorMessage}
            </p>
          </>
        ) : (
          <>
            <div className="flex items-center gap-3">
              <LoaderCircle className="h-5 w-5 animate-spin text-primary" />
              <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
                {dictionary.common.sidebar.oidcCallbackLoadingTitle}
              </h1>
            </div>
            <p className="mt-3 text-sm leading-7 text-muted-foreground">
              {dictionary.common.sidebar.oidcCallbackLoadingBody}
            </p>
          </>
        )}
      </section>
    </main>
  );
}
