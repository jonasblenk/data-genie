import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { useQueryClient } from "@tanstack/react-query";
import { LoaderCircle } from "lucide-react";
import { useEffect, useState } from "react";

import { clearOidcSignInState, finishOidcSignIn } from "@/lib/auth";
import { completeConnectorPluginAuth, completeUserPluginAuth, getApiBaseUrl, getSessionSummary } from "@/lib/api";
import { useCurrentDictionary } from "@/lib/i18n";
import { readSearchString } from "@/lib/route-search";

const PLUGIN_OAUTH_EXCHANGE_STATUS_PREFIX = "plugin-oauth-exchange-status:";
const PLUGIN_OAUTH_EXCHANGE_ERROR_PREFIX = "plugin-oauth-exchange-error:";

export const Route = createFileRoute("/auth/callback")({
  validateSearch: (search: Record<string, unknown>) => ({
    code: readSearchString(search, "code"),
    state: readSearchString(search, "state"),
    error: readSearchString(search, "error"),
    pluginId: readSearchString(search, "pluginId"),
    authMode: readSearchString(search, "authMode"),
    connectorId: readSearchString(search, "connectorId"),
  }),
  component: OidcCallbackPage,
});

function OidcCallbackPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const search = Route.useSearch();
  const dictionary = useCurrentDictionary();
  const [errorMessage, setErrorMessage] = useState<string | null>(
    search.error ? `Google sign-in failed: ${search.error}` : null,
  );
  const storedPluginContext = (() => {
    if (typeof window === "undefined") {
      return null;
    }
    const raw = window.sessionStorage.getItem("user-plugin-auth-context");
    if (!raw) {
      return null;
    }
    try {
      return JSON.parse(raw) as { pluginId?: string; pluginLabel?: string; returnPath?: string } | null;
    } catch {
      return null;
    }
  })();
  const pluginLabel = storedPluginContext?.pluginLabel ?? search.pluginId ?? "plugin";

  useEffect(() => {
    if (search.error) {
      clearOidcSignInState();
      return;
    }

    if (!search.code || !search.state) {
      return;
    }

    if (search.connectorId) {
      const exchangeKey = `${search.connectorId}:${search.code}:${search.state}`;
      const statusKey = `${PLUGIN_OAUTH_EXCHANGE_STATUS_PREFIX}${exchangeKey}`;
      const errorKey = `${PLUGIN_OAUTH_EXCHANGE_ERROR_PREFIX}${exchangeKey}`;
      const pluginId = search.pluginId ?? storedPluginContext?.pluginId ?? "plugin";
      const userPluginMode = search.authMode === "user";
      const parsedUserContext = userPluginMode ? storedPluginContext : null;
      const redirectPath = userPluginMode ? (parsedUserContext?.returnPath || "/settings/integrations") : "/admin/connectors";

      const finalizeFromStoredState = () => {
        const storedStatus = window.sessionStorage.getItem(statusKey);
        const storedError = window.sessionStorage.getItem(errorKey);

        if (storedStatus === "completed") {
          window.sessionStorage.removeItem(statusKey);
          window.sessionStorage.removeItem(errorKey);
          window.location.replace(redirectPath);
          return true;
        }

        if (storedError) {
          window.sessionStorage.removeItem(statusKey);
          window.sessionStorage.removeItem(errorKey);
          setErrorMessage(storedError);
          return true;
        }

        return false;
      };

      if (finalizeFromStoredState()) {
        return;
      }

      const storedStatus = window.sessionStorage.getItem(statusKey);
      if (storedStatus === "pending") {
        const pollId = window.setInterval(() => {
          if (finalizeFromStoredState()) {
            window.clearInterval(pollId);
          }
        }, 200);

        return () => {
          window.clearInterval(pollId);
        };
      }

      window.sessionStorage.setItem(statusKey, "pending");

      void (async () => {
        try {
          const redirectUri = `${window.location.origin}/auth/callback?pluginId=${encodeURIComponent(pluginId)}&connectorId=${encodeURIComponent(search.connectorId)}${userPluginMode ? "&authMode=user" : ""}`;
          if (userPluginMode) {
            await completeUserPluginAuth(pluginId, search.connectorId, {
              code: search.code,
              state: search.state,
              redirectUri,
            });
            await queryClient.invalidateQueries({ queryKey: ["approval-connectors"] });
            await queryClient.invalidateQueries({ queryKey: ["approvals"] });
            await queryClient.invalidateQueries({ queryKey: ["user-plugin-connections"] });
          } else {
            await completeConnectorPluginAuth(search.connectorId, pluginId, {
              code: search.code,
              state: search.state,
              redirectUri,
            });
          }
          window.sessionStorage.setItem(statusKey, "completed");
          window.sessionStorage.removeItem(errorKey);
          if (userPluginMode) {
            window.sessionStorage.removeItem("user-plugin-auth-context");
          }
          window.location.replace(redirectPath);
        } catch (error) {
          const message = error instanceof Error ? error.message : `${pluginLabel} auth could not be completed.`;
          window.sessionStorage.removeItem(statusKey);
          window.sessionStorage.setItem(errorKey, message);
          setErrorMessage(message);
        }
      })();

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
          setErrorMessage(error instanceof Error ? error.message : "Google sign-in could not be completed.");
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [navigate, pluginLabel, queryClient, search.authMode, search.code, search.connectorId, search.error, search.pluginId, search.state, storedPluginContext]);

  return (
    <main className="flex min-h-screen items-center justify-center px-4 py-10">
      <section className="app-shell-card w-full max-w-xl p-6 sm:p-8">
        {errorMessage ? (
          <>
              <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
                {search.connectorId
                ? dictionary.common.sidebar.pluginAuthCallbackErrorTitle
                : dictionary.common.sidebar.oidcCallbackErrorTitle}
              </h1>
            <p className="mt-3 text-sm leading-7 text-muted-foreground">{errorMessage}</p>
          </>
        ) : (
          <>
            <div className="flex items-center gap-3">
              <LoaderCircle className="h-5 w-5 animate-spin text-primary" />
              <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
                {search.connectorId
                  ? dictionary.common.sidebar.pluginAuthCallbackLoadingTitle
                  : dictionary.common.sidebar.oidcCallbackLoadingTitle}
              </h1>
            </div>
            <p className="mt-3 text-sm leading-7 text-muted-foreground">
              {search.connectorId
                ? dictionary.common.sidebar.pluginAuthCallbackLoadingBody.replace("{plugin}", pluginLabel)
                : dictionary.common.sidebar.oidcCallbackLoadingBody}
            </p>
          </>
        )}
      </section>
    </main>
  );
}
