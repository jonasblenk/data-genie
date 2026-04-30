import { buildApiAuthHeaders, markSsoSessionActive } from "@/lib/auth";

import {
  buildApiRequestInit,
  getApiBaseUrl,
  readJsonResponse,
} from "./core";
import type { SessionSummary } from "./types";

export async function getSessionSummary() {
  const apiBaseUrl = getApiBaseUrl();
  const authHeaders = buildApiAuthHeaders();

  try {
    const response = await fetch(`${apiBaseUrl}/api/auth/session`, {
      ...buildApiRequestInit({
        headers: authHeaders,
      }),
      cache: "no-store",
    });

    if (response.status === 401 && "Authorization" in authHeaders) {
      const fallbackResponse = await fetch(`${apiBaseUrl}/api/auth/session`, {
        credentials: "include",
        cache: "no-store",
      });

      if (!fallbackResponse.ok) {
        throw new Error("Session API is not available.");
      }

      const fallbackPayload = await readJsonResponse<{
        authenticated: boolean;
        auth_mode: string;
        provider: {
          mode: string;
          issuer_url: string | null;
          client_id: string | null;
          audience: string | null;
          hosted_domain: string | null;
        };
      }>(fallbackResponse);
      const rejectedPayload = await readJsonResponse<{
        detail?: string;
        auth_error_code?: string | null;
      }>(response);
      const authErrorCode =
        rejectedPayload.auth_error_code ??
        response.headers.get("X-Data-Genie-Auth-Error-Code");
      markSsoSessionActive(false);

      return {
        apiOnline: true,
        authenticated: false,
        userDisplayName: null,
        userProfileImageUrl: null,
        userEmail: null,
        userIdentityProvider: null,
        authMode: fallbackPayload.auth_mode,
        authError:
          authErrorCode === "token_expired"
            ? "The current sign-in has expired."
            : rejectedPayload.detail ?? "The current sign-in could not be verified.",
        authErrorCode,
        tokenRejected: true,
        tokenExpiresAt: null,
        provider: {
          mode: fallbackPayload.provider.mode,
          issuerUrl: fallbackPayload.provider.issuer_url,
          clientId: fallbackPayload.provider.client_id,
          audience: fallbackPayload.provider.audience,
          hostedDomain: fallbackPayload.provider.hosted_domain,
        },
      } satisfies SessionSummary;
    }

    if (!response.ok) {
      throw new Error("Session API is not available.");
    }

    const payload = await readJsonResponse<{
      authenticated: boolean;
      auth_mode: string;
      provider: {
        mode: string;
        issuer_url: string | null;
        client_id: string | null;
        audience: string | null;
        hosted_domain: string | null;
      };
      user: {
        email: string;
        display_name: string;
        profile_image_url: string | null;
        identity_provider: string;
      } | null;
      token_expires_at: string | null;
    }>(response);
    markSsoSessionActive(
      Boolean(payload.authenticated && payload.user?.identity_provider !== "development"),
    );

    return {
      apiOnline: true,
      authenticated: payload.authenticated,
      userDisplayName: payload.user?.display_name ?? null,
      userProfileImageUrl: payload.user?.profile_image_url ?? null,
      userEmail: payload.user?.email ?? null,
      userIdentityProvider: payload.user?.identity_provider ?? null,
      authMode: payload.auth_mode,
      authError: null,
      authErrorCode: null,
      tokenRejected: false,
      tokenExpiresAt: payload.token_expires_at,
      provider: {
        mode: payload.provider.mode,
        issuerUrl: payload.provider.issuer_url,
        clientId: payload.provider.client_id,
        audience: payload.provider.audience,
        hostedDomain: payload.provider.hosted_domain,
      },
    } satisfies SessionSummary;
  } catch {
    markSsoSessionActive(false);
    return {
      apiOnline: false,
      authenticated: true,
      userDisplayName: null,
      userProfileImageUrl: null,
      userEmail: null,
      userIdentityProvider: null,
      authMode: "development",
      authError: null,
      authErrorCode: null,
      tokenRejected: false,
      tokenExpiresAt: null,
      provider: {
        mode: "development",
        issuerUrl: null,
        clientId: null,
        audience: null,
        hostedDomain: null,
      },
    } satisfies SessionSummary;
  }
}
