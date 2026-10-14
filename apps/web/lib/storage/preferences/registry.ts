import {
  readBooleanFromLocalStorage,
  readJsonFromLocalStorage,
  writeJsonToLocalStorage,
} from "@/lib/storage/browser-storage";
export const getWebSearchPreferenceStorageKey = () =>
  "data-genie-chat-web-search-enabled";
export const getStoredWebSearchPreference = () =>
  readBooleanFromLocalStorage(getWebSearchPreferenceStorageKey());
export const persistWebSearchPreference = (enabled: boolean) =>
  writeJsonToLocalStorage(getWebSearchPreferenceStorageKey(), enabled);

export function readStoredPreference<T>(key: string, fallback: T): T {
  if (typeof fallback === "boolean")
    return readBooleanFromLocalStorage(key, fallback) as T;
  const value = readJsonFromLocalStorage(key);
  return value === null ? fallback : (value as T);
}
export function writeStoredPreference<T>(key: string, value: T) {
  writeJsonToLocalStorage(key, value);
}
