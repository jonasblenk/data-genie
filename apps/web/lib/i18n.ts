import { useSyncExternalStore } from "react";

import deDictionary from "@/lib/i18n/de.json";
import enDictionary from "@/lib/i18n/en.json";
import { getLocalStorageItem, setLocalStorageItem } from "@/lib/storage/browser-storage";

export const locales = ["en", "de"] as const;
export type Locale = (typeof locales)[number];
export const localeStorageKey = "data-genie-locale";
const localeChangeEvent = "data-genie-locale-change";

export const defaultLocale: Locale = "en";

const dictionaries = {
  en: enDictionary,
  de: deDictionary,
} satisfies Record<Locale, typeof enDictionary>;

export type Dictionary = typeof enDictionary;

export function isLocale(value: string | undefined): value is Locale {
  return locales.includes(value as Locale);
}

export function resolveLocale(value: string | null | undefined): Locale {
  const candidate = value ?? undefined;
  return isLocale(candidate) ? candidate : defaultLocale;
}

export function getDictionary(locale: string | null | undefined): Dictionary {
  return dictionaries[resolveLocale(locale)];
}

export function persistLocale(locale: Locale) {
  if (typeof window === "undefined") {
    return;
  }

  setLocalStorageItem(localeStorageKey, locale);
  window.dispatchEvent(new CustomEvent(localeChangeEvent, { detail: locale }));
}

export function detectBrowserLocale(): Locale {
  if (typeof window === "undefined") {
    return defaultLocale;
  }

  const storedLocale = getLocalStorageItem(localeStorageKey);
  if (storedLocale && isLocale(storedLocale)) {
    return storedLocale;
  }

  const browserLocale = window.navigator.language.split(",")[0]?.split("-")[0];
  return resolveLocale(browserLocale);
}

export function getCurrentLocale(): Locale {
  return detectBrowserLocale();
}

export function subscribeToLocaleChange(onStoreChange: () => void) {
  if (typeof window === "undefined") {
    return () => {};
  }

  const handleStorage = (event: StorageEvent) => {
    if (event.key === localeStorageKey) {
      onStoreChange();
    }
  };
  const handleLocaleChange = () => {
    onStoreChange();
  };

  window.addEventListener("storage", handleStorage);
  window.addEventListener(localeChangeEvent, handleLocaleChange);

  return () => {
    window.removeEventListener("storage", handleStorage);
    window.removeEventListener(localeChangeEvent, handleLocaleChange);
  };
}

export function useCurrentLocale() {
  return useSyncExternalStore(subscribeToLocaleChange, getCurrentLocale, () => defaultLocale);
}

export function useCurrentDictionary() {
  return getDictionary(useCurrentLocale());
}
