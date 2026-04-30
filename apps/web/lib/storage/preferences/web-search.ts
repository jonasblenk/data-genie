import {
  getStoredWebSearchPreference,
  getWebSearchPreferenceStorageKey,
  persistWebSearchPreference,
} from "@/lib/storage/preferences/registry";
import { useStoredValue } from "@/lib/storage/use-stored-value";

export { getStoredWebSearchPreference, persistWebSearchPreference };

export function useWebSearchPreference() {
  return useStoredValue(getWebSearchPreferenceStorageKey(), getStoredWebSearchPreference());
}
