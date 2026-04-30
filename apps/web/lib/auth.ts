import { useSyncExternalStore } from "react";

import { buildDevAuthHeaders, isDevAuthActorEnabled } from "@/lib/dev-auth";
import {
  getLocalStorageItem,
  readStringFromLocalStorage,
  removeLocalStorageItem,
  setLocalStorageItem,
} from "@/lib/storage/browser-storage";

export const oidcBearerTokenStorageKey = "data-genie-oidc-bearer-token";
const ssoSessionActiveStorageKey = "data-genie-sso-session-active";
const oidcPkceVerifierStorageKey = "data-genie-oidc-pkce-verifier";
const oidcStateStorageKey = "data-genie-oidc-state";
const oidcRedirectPathStorageKey = "data-genie-oidc-redirect-path";
const authChangeEvent = "data-genie-auth-change";
const pendingOidcSignIns = new Map<string, Promise<string>>();

export type AuthProviderConfig = {
  mode: string;
  issuerUrl: string | null;
  clientId: string | null;
  audience: string | null;
  hostedDomain: string | null;
};

type OidcDiscoveryDocument = {
  authorization_endpoint: string;
  token_endpoint: string;
};

export function getStoredOidcBearerToken(): string | null {
  return readStringFromLocalStorage(oidcBearerTokenStorageKey);
}

export function isSsoSessionActive() {
  return getLocalStorageItem(ssoSessionActiveStorageKey) === "true";
}

export function markSsoSessionActive(active: boolean) {
  if (typeof window === "undefined") {
    return;
  }
  if (active) {
    setLocalStorageItem(ssoSessionActiveStorageKey, "true");
  } else {
    removeLocalStorageItem(ssoSessionActiveStorageKey);
  }
  window.dispatchEvent(new CustomEvent(authChangeEvent));
}

export function getValidStoredOidcBearerToken(): string | null {
  const token = getStoredOidcBearerToken();
  if (!token) {
    return null;
  }

  if (isOidcBearerTokenExpired(token)) {
    clearOidcBearerToken();
    return null;
  }

  return token;
}

export function persistOidcBearerToken(token: string) {
  if (typeof window === "undefined") {
    return;
  }

  const normalized = token.trim();
  if (!normalized) {
    removeLocalStorageItem(oidcBearerTokenStorageKey);
  } else {
    setLocalStorageItem(oidcBearerTokenStorageKey, normalized);
  }
  window.dispatchEvent(new CustomEvent(authChangeEvent));
}

export function clearOidcBearerToken() {
  if (typeof window === "undefined") {
    return;
  }

  removeLocalStorageItem(oidcBearerTokenStorageKey);
  window.dispatchEvent(new CustomEvent(authChangeEvent));
}

export function clearOidcSignInState() {
  if (typeof window === "undefined") {
    return;
  }

  removeLocalStorageItem(oidcPkceVerifierStorageKey);
  removeLocalStorageItem(oidcStateStorageKey);
  removeLocalStorageItem(oidcRedirectPathStorageKey);
}

export async function beginOidcSignIn({
  provider,
}: {
  provider: AuthProviderConfig;
}) {
  if (typeof window === "undefined") {
    return;
  }
  if (
    (provider.mode !== "oidc" && provider.mode !== "google_sso") ||
    !provider.issuerUrl ||
    !provider.clientId
  ) {
    throw new Error("Google SSO sign-in is not configured.");
  }

  const discovery = await fetchOidcDiscoveryDocument(provider.issuerUrl);
  const verifier = createRandomString(64);
  const challenge = await buildPkceChallenge(verifier);
  const state = createRandomString(32);
  const redirectPath = window.location.pathname + window.location.search;
  const redirectUri = `${window.location.origin}/auth/callback`;
  const params = new URLSearchParams({
    client_id: provider.clientId,
    redirect_uri: redirectUri,
    response_type: "code",
    scope: "openid profile email",
    access_type: "offline",
    prompt: "consent",
    code_challenge: challenge,
    code_challenge_method: "S256",
    state,
  });
  if (provider.audience) {
    params.set("audience", provider.audience);
  }
  if (provider.hostedDomain) {
    params.set("hd", provider.hostedDomain);
  }

  setLocalStorageItem(oidcPkceVerifierStorageKey, verifier);
  setLocalStorageItem(oidcStateStorageKey, state);
  setLocalStorageItem(oidcRedirectPathStorageKey, redirectPath);
  window.location.assign(`${discovery.authorization_endpoint}?${params.toString()}`);
}

export async function finishOidcSignIn({
  apiBaseUrl,
  code,
  state,
}: {
  apiBaseUrl: string;
  code: string;
  state: string;
}) {
  if (typeof window === "undefined") {
    throw new Error("SSO callback handling requires a browser environment.");
  }

  const expectedState = getLocalStorageItem(oidcStateStorageKey);
  const verifier = getLocalStorageItem(oidcPkceVerifierStorageKey);
  if (!expectedState || !verifier || expectedState !== state) {
    clearOidcSignInState();
    throw new Error("SSO callback state could not be verified.");
  }

  const exchangeKey = `${apiBaseUrl}:${code}:${state}`;
  const pendingExchange = pendingOidcSignIns.get(exchangeKey);
  if (pendingExchange) {
    return pendingExchange;
  }

  const exchangePromise = (async () => {
    const redirectUri = `${window.location.origin}/auth/callback`;
    const response = await fetch(`${apiBaseUrl}/api/auth/google/exchange`, {
      method: "POST",
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        code,
        redirect_uri: redirectUri,
        code_verifier: verifier,
      }),
    });
    if (!response.ok) {
      const payload = (await readJsonSafely(response)) as { detail?: string } | null;
      throw new Error(payload?.detail ?? "Google SSO token exchange failed.");
    }

    clearOidcBearerToken();
    markSsoSessionActive(true);
    const redirectPath = getLocalStorageItem(oidcRedirectPathStorageKey) ?? "/";
    clearOidcSignInState();
    return redirectPath;
  })();

  pendingOidcSignIns.set(exchangeKey, exchangePromise);
  try {
    return await exchangePromise;
  } finally {
    pendingOidcSignIns.delete(exchangeKey);
  }
}

export async function signOutOidcSession(apiBaseUrl: string) {
  clearOidcBearerToken();
  markSsoSessionActive(false);
  if (typeof window === "undefined") {
    return;
  }

  await fetch(`${apiBaseUrl}/api/auth/logout`, {
    method: "POST",
    credentials: "include",
  });
  window.dispatchEvent(new CustomEvent(authChangeEvent));
}

export function buildApiAuthHeaders(): Record<string, string> {
  if (isSsoSessionActive()) {
    return {};
  }

  const bearerToken = getValidStoredOidcBearerToken();
  if (bearerToken) {
    return {
      Authorization: `Bearer ${bearerToken}`,
    };
  }

  if (isDevAuthActorEnabled()) {
    return buildDevAuthHeaders();
  }

  return {};
}

function subscribeToAuthChanges(callback: () => void) {
  if (typeof window === "undefined") {
    return () => {};
  }

  const handleStorage = (event: StorageEvent) => {
    if (event.key === oidcBearerTokenStorageKey || event.key === ssoSessionActiveStorageKey) {
      callback();
    }
  };
  const handleChange = () => {
    callback();
  };

  window.addEventListener("storage", handleStorage);
  window.addEventListener(authChangeEvent, handleChange);

  return () => {
    window.removeEventListener("storage", handleStorage);
    window.removeEventListener(authChangeEvent, handleChange);
  };
}

export function useAuthCredentialsVersion() {
  return useSyncExternalStore(subscribeToAuthChanges, getAuthCredentialsSnapshot, () => "");
}

function getAuthCredentialsSnapshot() {
  const bearerToken = getStoredOidcBearerToken() ?? "";
  return `${bearerToken}:${isSsoSessionActive() ? "1" : "0"}`;
}

function isOidcBearerTokenExpired(token: string) {
  const payload = readJwtPayload(token);
  const exp = payload?.exp;
  if (typeof exp !== "number" || !Number.isFinite(exp)) {
    return false;
  }

  return exp * 1000 <= Date.now();
}

function readJwtPayload(token: string): Record<string, unknown> | null {
  const [, payload] = token.split(".");
  if (!payload) {
    return null;
  }

  try {
    const normalized = payload.replace(/-/g, "+").replace(/_/g, "/");
    const padded = normalized.padEnd(Math.ceil(normalized.length / 4) * 4, "=");
    return JSON.parse(atob(padded)) as Record<string, unknown>;
  } catch {
    return null;
  }
}

async function readJsonSafely(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    return null;
  }
}

async function fetchOidcDiscoveryDocument(issuerUrl: string): Promise<OidcDiscoveryDocument> {
  const response = await fetch(`${issuerUrl.replace(/\/$/, "")}/.well-known/openid-configuration`, {
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error("SSO discovery document could not be loaded.");
  }

  const payload = (await response.json()) as Partial<OidcDiscoveryDocument>;
  if (!payload.authorization_endpoint || !payload.token_endpoint) {
    throw new Error("SSO discovery document is missing required endpoints.");
  }
  return {
    authorization_endpoint: payload.authorization_endpoint,
    token_endpoint: payload.token_endpoint,
  };
}

function createRandomString(length: number) {
  const values = new Uint8Array(length);
  crypto.getRandomValues(values);
  return toBase64Url(values);
}

async function buildPkceChallenge(verifier: string) {
  const encodedVerifier = new TextEncoder().encode(verifier);
  const digest = await crypto.subtle.digest("SHA-256", encodedVerifier);
  return toBase64Url(new Uint8Array(digest));
}

function toBase64Url(bytes: Uint8Array) {
  let binary = "";
  for (const byte of bytes) {
    binary += String.fromCharCode(byte);
  }
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
}
