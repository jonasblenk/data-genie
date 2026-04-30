import { createFileRoute } from "@tanstack/react-router";

import { readOptionalSearchString, readSearchLiteral, readSearchString } from "@/lib/route-search";
import { SearchPage, type SearchSearchParams } from "@/src/features/search/search-page";
import { useCurrentLocale } from "@/lib/i18n";

export const Route = createFileRoute("/(app)/search")({
  validateSearch: (search: Record<string, unknown>): SearchSearchParams => ({
    q: readSearchString(search, "q"),
    connectors: readOptionalSearchString(search, "connectors"),
    lexical: readSearchLiteral(search, "lexical", "off"),
  }),
  component: SearchRoute,
});

function SearchRoute() {
  const locale = useCurrentLocale();
  const query = Route.useSearch();

  return <SearchPage locale={locale} search={query} />;
}
