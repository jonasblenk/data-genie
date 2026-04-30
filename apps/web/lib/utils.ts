import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function getBrowserLocales(): readonly string[] | undefined {
  if (typeof window === "undefined") return undefined;
  const locales = window.navigator.languages.filter((l) => l.trim().length > 0);
  if (locales.length > 0) return locales;
  const lang = window.navigator.language.trim();
  return lang.length > 0 ? [lang] : undefined;
}

