import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  clearLocalStorage,
  getLocalStorageItem,
  setLocalStorageItem,
} from "@/lib/storage/browser-storage";

describe("finishOidcSignIn", () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    clearLocalStorage();
    vi.resetModules();
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    clearLocalStorage();
    vi.restoreAllMocks();
  });

  it("deduplicates concurrent exchanges for the same Google callback", async () => {
    setLocalStorageItem("data-genie-oidc-state", "callback-state");
    setLocalStorageItem("data-genie-oidc-pkce-verifier", "callback-verifier");
    setLocalStorageItem("data-genie-oidc-redirect-path", "/connectors");

    let resolveFetch!: (value: Response) => void;
    const fetchMock = vi.fn(
      () =>
        new Promise<Response>((resolve) => {
          resolveFetch = resolve;
        }),
    );
    globalThis.fetch = fetchMock as typeof fetch;

    const { finishOidcSignIn } = await import("./auth");

    const firstCall = finishOidcSignIn({
      apiBaseUrl: "http://localhost:8000",
      code: "google-code",
      state: "callback-state",
    });
    const secondCall = finishOidcSignIn({
      apiBaseUrl: "http://localhost:8000",
      code: "google-code",
      state: "callback-state",
    });

    expect(fetchMock).toHaveBeenCalledTimes(1);

    resolveFetch(
      new Response("{}", {
        status: 200,
        headers: {
          "Content-Type": "application/json",
        },
      }),
    );

    await expect(firstCall).resolves.toBe("/connectors");
    await expect(secondCall).resolves.toBe("/connectors");
    expect(getLocalStorageItem("data-genie-sso-session-active")).toBe("true");
  });
});
