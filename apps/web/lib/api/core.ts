import { buildApiAuthHeaders } from "@/lib/auth";

type JsonPrimitive = string | number | boolean | null;
type JsonValue = JsonPrimitive | JsonValue[] | { [key: string]: JsonValue };

export function getApiBaseUrl() {
  return (
    window.__DATA_GENIE_RUNTIME_CONFIG__?.apiBaseUrl ??
    import.meta.env.VITE_API_BASE_URL ??
    "http://localhost:8000"
  );
}

export function buildApiRequestInit(init: RequestInit = {}) {
  const headers = new Headers(init.headers ?? undefined);
  const authHeaders = buildApiAuthHeaders();
  for (const [key, value] of Object.entries(authHeaders)) {
    headers.set(key, value);
  }

  return {
    ...init,
    headers,
    credentials: "include" as const,
  };
}

export async function apiFetch(path: string, init: RequestInit = {}) {
  return fetch(`${getApiBaseUrl()}${path}`, buildApiRequestInit(init));
}

function shouldSerializeJsonBody(body: unknown): body is JsonValue | Record<string, unknown> {
  return body !== undefined && body !== null && typeof body !== "string" && !(body instanceof FormData);
}

export async function readJsonResponse<T>(response: Response) {
  return (await response.json()) as T;
}

export async function readErrorDetail(response: Response) {
  const payload = (await response.json().catch(() => null)) as { detail?: unknown } | null;
  return typeof payload?.detail === "string" && payload.detail.trim() ? payload.detail : null;
}

export async function ensureOk(response: Response, fallbackMessage: string) {
  if (!response.ok) {
    throw new Error((await readErrorDetail(response)) ?? fallbackMessage);
  }
  return response;
}

export async function apiJsonFetch<T>(
  path: string,
  init: Omit<RequestInit, "body"> & {
    body?: JsonValue | Record<string, unknown> | FormData | string | null;
  } = {},
  fallbackMessage: string,
) {
  const headers = new Headers(init.headers ?? undefined);
  let body: BodyInit | null | undefined;

  if (shouldSerializeJsonBody(init.body)) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(init.body);
  } else if (init.body !== undefined) {
    body = init.body;
  }

  const requestInit: RequestInit = { ...init, headers, body };
  const response = await apiFetch(path, requestInit);
  await ensureOk(response, fallbackMessage);
  return readJsonResponse<T>(response);
}

export function createJsonGet<T>(path: string, fallbackMessage: string) {
  return () =>
    apiJsonFetch<T>(path, { cache: "no-store" }, fallbackMessage);
}

export function createJsonPost<T>(path: string, fallbackMessage: string) {
  return (body?: JsonValue | Record<string, unknown>) =>
    apiJsonFetch<T>(path, { method: "POST", cache: "no-store", body }, fallbackMessage);
}

export function createJsonPut<T>(path: string, fallbackMessage: string) {
  return (body?: JsonValue | Record<string, unknown>) =>
    apiJsonFetch<T>(path, { method: "PUT", cache: "no-store", body }, fallbackMessage);
}

export function createJsonDelete<T>(path: string, fallbackMessage: string) {
  return () =>
    apiJsonFetch<T>(path, { method: "DELETE", cache: "no-store" }, fallbackMessage);
}

export function createJsonPatch<T>(path: string, fallbackMessage: string) {
  return (body?: JsonValue | Record<string, unknown>) =>
    apiJsonFetch<T>(path, { method: "PATCH", cache: "no-store", body }, fallbackMessage);
}
