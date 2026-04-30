import type { SessionSummary } from "@/lib/api";
import { isDevAuthActorEnabled } from "@/lib/dev-auth";

export function isSsoConfigured(session: Pick<SessionSummary, "authMode">) {
  return session.authMode === "oidc" || session.authMode === "google_sso";
}

export function isSsoAuthenticated(
  session: Pick<SessionSummary, "authMode" | "authenticated" | "userIdentityProvider">,
) {
  return isSsoConfigured(session) && session.authenticated && session.userIdentityProvider !== "development";
}

export function isSignedIn(session: Pick<SessionSummary, "authMode" | "authenticated" | "userIdentityProvider">) {
  if (isDevAuthActorEnabled()) {
    return true;
  }

  if (isSsoConfigured(session)) {
    return isSsoAuthenticated(session);
  }

  return false;
}

export function canStartSsoSignIn(session: Pick<SessionSummary, "provider">) {
  return session.provider.mode === "oidc" || session.provider.mode === "google_sso";
}