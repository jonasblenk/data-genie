export function getLocalStorageItem(key: string): string | null {
  if (typeof window === "undefined") {
    return null;
  }

  return window.localStorage.getItem(key);
}

export function setLocalStorageItem(key: string, value: string) {
  if (typeof window === "undefined") {
    return;
  }

  window.localStorage.setItem(key, value);
}

export function removeLocalStorageItem(key: string) {
  if (typeof window === "undefined") {
    return;
  }

  window.localStorage.removeItem(key);
}

export function clearLocalStorage() {
  if (typeof window === "undefined") {
    return;
  }

  window.localStorage.clear();
}

export function readBooleanFromLocalStorage(key: string, fallback = false): boolean {
  const raw = getLocalStorageItem(key);
  if (!raw) {
    return fallback;
  }

  if (raw === "true") {
    return true;
  }

  if (raw === "false") {
    return false;
  }

  try {
    return JSON.parse(raw) === true;
  } catch {
    return fallback;
  }
}

export function readJsonFromLocalStorage(key: string): unknown {
  const raw = getLocalStorageItem(key);
  if (!raw) {
    return null;
  }

  try {
    return JSON.parse(raw) as unknown;
  } catch {
    return null;
  }
}

export function writeJsonToLocalStorage(key: string, value: unknown) {
  setLocalStorageItem(key, JSON.stringify(value));
}

export function readStringFromLocalStorage(key: string): string | null {
  const raw = getLocalStorageItem(key);
  if (typeof raw !== "string") {
    return null;
  }

  const trimmed = raw.trim();
  return trimmed.length > 0 ? trimmed : null;
}
