import {
  getLocalStorageItem,
  readJsonFromLocalStorage,
  writeJsonToLocalStorage,
} from "@/lib/storage/browser-storage";
import {
  PreferenceSurface,
  getConnectorPreferenceStorageKey,
} from "@/lib/storage/preferences/registry";
import { useStoredValue } from "@/lib/storage/use-stored-value";
import {
  allConnectorTypes,
  connectorOptions,
  normalizeSelectionValues,
  parseConnectorSelection,
  type VisibleConnectorType,
} from "@/lib/connector-selection";

function normalizeConnectorTypes(values: readonly unknown[]): VisibleConnectorType[] {
  return normalizeSelectionValues(values, connectorOptions);
}

export function getStoredConnectorSelection(
  surface: PreferenceSurface,
): VisibleConnectorType[] {
  const storageKey = getConnectorPreferenceStorageKey(surface);
  const raw = getLocalStorageItem(storageKey);
  if (!raw) {
    return allConnectorTypes;
  }

  const parsed = readJsonFromLocalStorage(storageKey);
  if (!Array.isArray(parsed)) {
    return parseConnectorSelection(raw);
  }

  return normalizeConnectorTypes(parsed);
}

export function persistConnectorSelection(
  surface: PreferenceSurface,
  connectorTypes: VisibleConnectorType[],
) {
  writeJsonToLocalStorage(
    getConnectorPreferenceStorageKey(surface),
    normalizeConnectorTypes(connectorTypes),
  );
}

export function resolveConnectorSelection(input: {
  surface: PreferenceSurface;
  override?: string;
}): VisibleConnectorType[] {
  if (typeof input.override === "string") {
    return parseConnectorSelection(input.override);
  }

  return getStoredConnectorSelection(input.surface);
}

