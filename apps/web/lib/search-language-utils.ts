import { SEARCH_LANGUAGE_CATALOG, type SearchLanguageId } from "@data-genie/shared";

export function formatSearchLanguageSummary(input: {
  languageIds: SearchLanguageId[];
  locale: "en" | "de";
  allLabel: string;
  noneLabel: string;
  availableLanguageIds?: SearchLanguageId[];
}): string {
  const availableLanguageIds = input.availableLanguageIds ?? input.languageIds;
  if (input.languageIds.length === 0) {
    return input.noneLabel;
  }
  if (
    availableLanguageIds.length > 0 &&
    input.languageIds.length === availableLanguageIds.length &&
    availableLanguageIds.every((languageId) => input.languageIds.includes(languageId))
  ) {
    return input.allLabel;
  }
  return input.languageIds
    .map((languageId) => getSearchLanguageLabel(languageId, input.locale))
    .join(", ");
}

export function getSearchLanguageLabel(
  languageId: SearchLanguageId,
  locale: "en" | "de",
): string {
  const record = SEARCH_LANGUAGE_CATALOG.find((entry) => entry.id === languageId);
  if (!record) {
    return languageId;
  }
  return record.label[locale];
}

export function normalizeSearchLanguages(values: readonly unknown[]): SearchLanguageId[] {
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

export function resolveSearchLanguages(input: {
  availableLanguageIds: SearchLanguageId[];
  defaultLanguageIds: SearchLanguageId[];
  requestedLanguageIds?: readonly unknown[];
}): SearchLanguageId[] {
  const available = normalizeSearchLanguages(input.availableLanguageIds);
  const defaults = normalizeSearchLanguages(input.defaultLanguageIds).filter((languageId) =>
    available.includes(languageId),
  );
  const requested = normalizeSearchLanguages(input.requestedLanguageIds ?? []).filter((languageId) =>
    available.includes(languageId),
  );
  if (requested.length > 0) {
    return requested;
  }
  if (defaults.length > 0) {
    return defaults;
  }
  return available.slice(0, 1);
}
