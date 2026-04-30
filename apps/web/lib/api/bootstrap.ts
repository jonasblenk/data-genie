import { apiJsonFetch, getApiBaseUrl } from "./core";
import type { SearchLanguageSettingsRecord } from "./types";
import { normalizeSearchLanguages } from "../search-language-utils";

export async function getSearchLanguageSettings() {
  const apiBaseUrl = getApiBaseUrl();

  try {
    const payload = await apiJsonFetch<{
      available_search_languages?: string[];
      default_search_languages?: string[];
    }>("/api/bootstrap", {
      credentials: "include",
      cache: "no-store",
    }, "Bootstrap API is not available.");

    return {
      available_search_languages: normalizeSearchLanguages(payload.available_search_languages ?? ["en", "de"]),
      default_search_languages: normalizeSearchLanguages(payload.default_search_languages ?? ["en", "de"]),
    } satisfies SearchLanguageSettingsRecord;
  } catch {
    return {
      available_search_languages: ["en", "de"],
      default_search_languages: ["en", "de"],
    } satisfies SearchLanguageSettingsRecord;
  }
}
