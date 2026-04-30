import type { AuthProviderConfig } from "@/lib/auth";

export type SessionSummary = {
  apiOnline: boolean;
  authenticated: boolean;
  userDisplayName: string | null;
  userProfileImageUrl: string | null;
  userEmail: string | null;
  userIdentityProvider: string | null;
  authMode: string;
  provider: AuthProviderConfig;
  authError: string | null;
  authErrorCode: string | null;
  tokenRejected: boolean;
  tokenExpiresAt: string | null;
};
