import { queryOptions } from "@tanstack/react-query";

import { getSearchLanguageSettings } from "./api/bootstrap";

export const searchLanguageSettingsQueryKey = ["search-language-settings"] as const;

export function searchLanguageSettingsQueryOptions() {
  return queryOptions({
    queryKey: searchLanguageSettingsQueryKey,
    queryFn: getSearchLanguageSettings,
  });
}
