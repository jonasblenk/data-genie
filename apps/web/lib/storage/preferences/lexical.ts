import {
  PreferenceSurface,
  getLexicalPreferenceStorageKey,
  getStoredLexicalPreference,
  persistLexicalPreference,
} from "@/lib/storage/preferences/registry";
import { useStoredValue } from "@/lib/storage/use-stored-value";

type LexicalPreferenceOverride = "on" | "off" | undefined;

export { PreferenceSurface, getStoredLexicalPreference, persistLexicalPreference };

export function resolveLexicalPreference(input: {
  surface: PreferenceSurface;
  override?: LexicalPreferenceOverride;
}): boolean {
  if (input.override === "on") {
    return true;
  }

  if (input.override === "off") {
    return false;
  }

  return getStoredLexicalPreference(input.surface);
}

export function useLexicalPreference(surface: PreferenceSurface) {
  return useStoredValue(getLexicalPreferenceStorageKey(surface), getStoredLexicalPreference(surface));
}
