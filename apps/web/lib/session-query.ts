import { queryOptions } from "@tanstack/react-query";

import { getSessionSummary, type SessionSummary } from "@/lib/api";

export const initialSessionSummary = {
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

export const sessionSummaryQueryKey = ["session-summary"] as const;

export function sessionSummaryQueryOptions(input: {
  authCredentialsVersion: string | number;
  devAuthActorId: string;
}) {
  return queryOptions({
    queryKey: [...sessionSummaryQueryKey, input] as const,
    queryFn: getSessionSummary,
  });
}
