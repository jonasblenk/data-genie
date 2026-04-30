import { SEARCH_LANGUAGE_CATALOG, type SearchLanguageId } from "@data-genie/shared";

import {
  getLocalStorageItem,
  readBooleanFromLocalStorage,
  readJsonFromLocalStorage,
  writeJsonToLocalStorage,
} from "@/lib/storage/browser-storage";

export const PreferenceSurface = {
  Chat: "chat",
  Search: "search",
} as const;

export type PreferenceSurface = (typeof PreferenceSurface)[keyof typeof PreferenceSurface];

type StoredSearchLanguagePreference = {
  explicit: boolean;
  languageIds: SearchLanguageId[];
};

const lexicalPreferenceStorageKeys = {
  [PreferenceSurface.Chat]: "data-genie-chat-lexical-enabled",
  [PreferenceSurface.Search]: "data-genie-search-lexical-enabled",
} as const satisfies Record<PreferenceSurface, string>;

const searchLanguageStorageKeys = {
  [PreferenceSurface.Chat]: "data-genie-chat-search-languages",
  [PreferenceSurface.Search]: "data-genie-search-search-languages",
} as const satisfies Record<PreferenceSurface, string>;

const connectorPreferenceStorageKeys = {
  [PreferenceSurface.Chat]: "data-genie-chat-connectors",
  [PreferenceSurface.Search]: "data-genie-search-connectors",
} as const satisfies Record<PreferenceSurface, string>;

const webSearchPreferenceStorageKey = "data-genie-chat-web-search-enabled";

export function getLexicalPreferenceStorageKey(surface: PreferenceSurface): string {
  return lexicalPreferenceStorageKeys[surface];
}

export function getSearchLanguagePreferenceStorageKey(surface: PreferenceSurface): string {
  return searchLanguageStorageKeys[surface];
}

export function getConnectorPreferenceStorageKey(surface: PreferenceSurface): string {
  return connectorPreferenceStorageKeys[surface];
}

export function getWebSearchPreferenceStorageKey(): string {
  return webSearchPreferenceStorageKey;
}

export function getStoredLexicalPreference(surface: PreferenceSurface): boolean {
  return readBooleanFromLocalStorage(getLexicalPreferenceStorageKey(surface));
}

export function persistLexicalPreference(surface: PreferenceSurface, enabled: boolean) {
  writeJsonToLocalStorage(getLexicalPreferenceStorageKey(surface), enabled);
}

export function getStoredWebSearchPreference(): boolean {
  return readBooleanFromLocalStorage(getWebSearchPreferenceStorageKey());
}

export function persistWebSearchPreference(enabled: boolean) {
  writeJsonToLocalStorage(getWebSearchPreferenceStorageKey(), enabled);
}

export function getStoredSearchLanguagePreference(
  surface: PreferenceSurface,
): StoredSearchLanguagePreference {
  const parsed = readJsonFromLocalStorage(getSearchLanguagePreferenceStorageKey(surface));
  if (parsed === null) {
    return { explicit: false, languageIds: [] };
  }

  if (
    typeof parsed === "object" &&
    parsed !== null &&
    "language_ids" in parsed &&
    Array.isArray((parsed as { language_ids?: unknown }).language_ids)
  ) {
    return {
      explicit: (parsed as { explicit?: unknown }).explicit === true,
      languageIds: normalizeStoredSearchLanguages(
        (parsed as { language_ids: SearchLanguageId[] }).language_ids,
      ),
    };
  }

  return { explicit: false, languageIds: [] };
}

export function persistSearchLanguages(
  surface: PreferenceSurface,
  languageIds: SearchLanguageId[],
) {
  writeJsonToLocalStorage(getSearchLanguagePreferenceStorageKey(surface), {
    explicit: true,
    language_ids: normalizeStoredSearchLanguages(languageIds),
  });
}

export function getStoredSearchLanguages(surface: PreferenceSurface): SearchLanguageId[] {
  return getStoredSearchLanguagePreference(surface).languageIds;
}

export function readStoredPreference<T>(storageKey: string, fallback: T): T {
  if (typeof fallback === "boolean") {
    return readBooleanFromLocalStorage(storageKey, fallback) as T;
  }

  const parsed = readJsonFromLocalStorage(storageKey);
  return parsed === null ? fallback : (parsed as T);
}

export function writeStoredPreference<T>(storageKey: string, value: T) {
  writeJsonToLocalStorage(storageKey, value);
}

function normalizeStoredSearchLanguages(values: readonly unknown[]): SearchLanguageId[] {
  const allowed = new Set<SearchLanguageId>(SEARCH_LANGUAGE_CATALOG.map((entry) => entry.id));
  const normalized: SearchLanguageId[] = [];
  const seen = new Set<SearchLanguageId>();
  for (const value of values) {
    if (typeof value !== "string") {
      continue;
    }
    const candidate = value.trim().toLowerCase() as SearchLanguageId;
    if (!allowed.has(candidate) || seen.has(candidate)) {
      continue;
    }
    seen.add(candidate);
    normalized.push(candidate);
  }
  return normalized;
}
