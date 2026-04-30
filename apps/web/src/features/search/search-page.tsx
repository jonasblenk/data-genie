import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { FileSearch, LoaderCircle, Search, SearchX, ShieldCheck } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { AppMultiSelect } from "@/components/app-select";
import { CompactCitationList } from "@/components/compact-citation-list";
import { Button } from "@/components/ui/button";
import { ToggleChip } from "@/components/ui/toggle-chip";
import { useAuthCredentialsVersion } from "@/lib/auth";
import { getApiBaseUrl } from "@/lib/api";
import {
  allConnectorTypes,
  connectorOptions,
  formatConnectorSummary,
  noConnectorTypes,
  parseConnectorSelectionFromFormData,
  serializeConnectorSelection,
  type VisibleConnectorType,
} from "@/lib/connector-selection";
import { useDevAuthActorId } from "@/lib/dev-auth";
import { getDictionary, type Locale } from "@/lib/i18n";
import {
  PreferenceSurface,
  resolveLexicalPreference,
  useLexicalPreference,
} from "@/lib/storage/preferences/lexical";
import {
  persistConnectorSelection,
  resolveConnectorSelection,
} from "@/lib/storage/preferences/connectors";
import { searchPageQueryOptions } from "./search-query";

export type SearchSearchParams = {
  q: string;
  connectors?: string;
  lexical?: "off";
};

const SEARCH_PAGE_SIZE = 10;
const SEARCH_PAGE_MAX_RESULTS = 30;

type SearchLoadingMode = "search" | "load-more" | null;

const initialSearchData = {
  apiBaseUrl: getApiBaseUrl(),
  apiOnline: true,
  attempted: false,
  query: "",
  connectorTypes: allConnectorTypes,
  noSourcesSelected: false,
  results: [],
};

export function SearchPage({
  locale,
  search,
}: {
  locale: Locale;
  search: SearchSearchParams;
}) {
  const devAuthActorId = useDevAuthActorId();
  const authCredentialsVersion = useAuthCredentialsVersion();
  const navigate = useNavigate();
  const dictionary = getDictionary(locale);
  const t = dictionary.searchPage;
  const query = search.q.trim();
  const connectorTypes = resolveConnectorSelection({
    surface: "search",
    override: search.connectors,
  });
  const lexicalEnabled = resolveLexicalPreference({
    surface: PreferenceSurface.Search,
    override: search.lexical,
  });
  const [, setStoredLexicalEnabled] = useLexicalPreference(PreferenceSurface.Search);
  const connectorSelectionKey = serializeConnectorSelection(connectorTypes) ?? "__all__";
  const [selectedConnectorTypes, setSelectedConnectorTypes] =
    useState<VisibleConnectorType[]>(connectorTypes);
  const searchRequestKey = [
    query,
    connectorSelectionKey,
    lexicalEnabled ? "lexical-on" : "lexical-off",
    authCredentialsVersion,
    devAuthActorId,
  ].join("::");
  const [lexicalSelection, setLexicalSelection] = useState(lexicalEnabled);
  const searchInputRef = useRef<HTMLInputElement | null>(null);
  const [searchLimitState, setSearchLimitState] = useState({
    searchKey: searchRequestKey,
    limit: SEARCH_PAGE_SIZE,
  });
  const [pendingAction, setPendingAction] = useState<SearchLoadingMode>(null);
  const searchLimit =
    searchLimitState.searchKey === searchRequestKey ? searchLimitState.limit : SEARCH_PAGE_SIZE;
  const searchQuery = useQuery(
    searchPageQueryOptions({
      authCredentialsVersion,
      connectorTypes,
      devAuthActorId,
      lexicalEnabled,
      limit: searchLimit,
      query,
    }),
  );
  const data = searchQuery.data ?? initialSearchData;
  const shouldShowLoading = query.length > 0 && connectorTypes.length > 0;
  const activeLoadingMode = searchQuery.isFetching && shouldShowLoading
    ? (pendingAction ?? (searchLimit > SEARCH_PAGE_SIZE ? "load-more" : "search"))
    : null;
  const isSearching = activeLoadingMode === "search";
  const isLoadingMore = activeLoadingMode === "load-more";

  useEffect(() => {
    setSelectedConnectorTypes(connectorTypes);
  }, [connectorSelectionKey]);

  useEffect(() => {
    setLexicalSelection(lexicalEnabled);
  }, [lexicalEnabled]);

  useEffect(() => {
    if (searchLimitState.searchKey !== searchRequestKey) {
      setSearchLimitState({
        searchKey: searchRequestKey,
        limit: SEARCH_PAGE_SIZE,
      });
    }
  }, [searchLimitState.searchKey, searchRequestKey]);

  useEffect(() => {
    if (!searchQuery.isFetching) {
      setPendingAction(null);
    }
  }, [searchQuery.isFetching]);

  useEffect(() => {
    searchInputRef.current?.focus();
  }, []);

  function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const formData = new FormData(event.currentTarget);
    const nextQuery = String(formData.get("q") ?? "").trim();
    const nextConnectors = parseConnectorSelectionFromFormData(formData.getAll("connector"));
    const nextLexicalEnabled = formData.get("lexical") === "enabled";
    persistConnectorSelection("search", nextConnectors);
    setStoredLexicalEnabled(nextLexicalEnabled);

    if (nextQuery.length > 0 && nextConnectors.length > 0) {
      setPendingAction("search");
    } else {
      setPendingAction(null);
    }

    void navigate({
      to: "/search",
      search: {
        q: nextQuery,
        connectors: serializeConnectorSelection(nextConnectors),
        lexical: nextLexicalEnabled ? undefined : "off",
      },
    });
  }

  const connectorSummary = formatConnectorSummary({
    connectorTypes: selectedConnectorTypes,
    connectorAllLabel: t.form.connectorAll,
    connectorNoneLabel: t.form.connectorNone,
    connectorTypeLabels: dictionary.connectorTypes,
  });
  const activeConnectorSummary = formatConnectorSummary({
    connectorTypes,
    connectorAllLabel: t.form.connectorAll,
    connectorNoneLabel: t.form.connectorNone,
    connectorTypeLabels: dictionary.connectorTypes,
  });

  const hasResults =
    data.attempted && !data.noSourcesSelected && data.apiOnline && data.results.length > 0;
  const canLoadMore =
    hasResults && (isLoadingMore || (data.results.length >= searchLimit && searchLimit < SEARCH_PAGE_MAX_RESULTS));

  function handleLoadMore() {
    setPendingAction("load-more");

    setSearchLimitState((currentState) => ({
      searchKey: searchRequestKey,
      limit: Math.min(
        (currentState.searchKey === searchRequestKey ? currentState.limit : SEARCH_PAGE_SIZE) +
          SEARCH_PAGE_SIZE,
        SEARCH_PAGE_MAX_RESULTS,
      ),
    }));
  }

  return (
    <div className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden">
    <main className="mx-auto flex w-full max-w-384 flex-col gap-6 px-4 py-4 sm:px-6 lg:px-8">
      <section className="app-shell-card relative overflow-hidden p-6 sm:p-7">
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 opacity-[0.10] dark:opacity-[0.05]"
          style={{
            backgroundImage: "radial-gradient(hsl(var(--foreground)) 1px, transparent 1px)",
            backgroundSize: "20px 20px",
          }}
        />
        <form
          className="relative grid gap-4 xl:grid-cols-[minmax(0,1fr)_auto]"
          onSubmit={handleSubmit}
        >
          <label>
            <span className="sr-only">{t.form.queryLabel}</span>
            <input
              ref={searchInputRef}
              type="search"
              name="q"
              defaultValue={query}
              placeholder={t.form.queryPlaceholder}
              aria-label={t.form.queryLabel}
              className="app-input h-12 text-base"
            />
          </label>
          <div className="flex items-end">
            <Button
              type="submit"
              className="h-12 w-full px-6 text-base xl:w-auto"
              disabled={isSearching}
            >
              {isSearching ? (
                <>
                  <LoaderCircle className="mr-2 h-4 w-4 animate-spin" />
                  {t.loading.searchButton}
                </>
              ) : (
                t.form.submit
              )}
            </Button>
          </div>
          <div className="xl:col-span-2 flex flex-wrap items-start gap-3 pt-1 sm:flex-row sm:items-center">
            <AppMultiSelect
              name="connector"
              values={selectedConnectorTypes}
              summaryLabel={connectorSummary}
              ariaLabel={t.form.connectorLabel}
              size="compact"
              options={connectorOptions.map((option) => ({
                value: option,
                label: dictionary.connectorTypes[option],
              }))}
              specialOptions={[
                {
                  id: "all",
                  label: t.form.connectorAll,
                  active: selectedConnectorTypes.length === connectorOptions.length,
                  onSelect: () => {
                    setSelectedConnectorTypes(allConnectorTypes);
                    persistConnectorSelection("search", allConnectorTypes);
                  },
                },
                {
                  id: "none",
                  label: t.form.connectorNone,
                  active: selectedConnectorTypes.length === 0,
                  onSelect: () => {
                    setSelectedConnectorTypes(noConnectorTypes);
                    persistConnectorSelection("search", noConnectorTypes);
                  },
                },
              ]}
              onChange={(nextValues) => {
                const resolved = parseConnectorSelectionFromFormData(nextValues);
                setSelectedConnectorTypes(resolved);
                persistConnectorSelection("search", resolved);
              }}
              className="w-full sm:w-auto"
            />
            <ToggleChip
              name="lexical"
              checked={lexicalSelection}
              onCheckedChange={(checked) => {
                setLexicalSelection(checked);
                setStoredLexicalEnabled(checked);
              }}
              title={t.form.lexicalLabel}
              description={t.form.lexicalHint}
            />
          </div>
        </form>
      </section>

      {hasResults ? (
        <section className="flex flex-col gap-2 px-4 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="app-kicker text-[12px] ">{t.resultsTitle}</p>
          </div>
          <div className="sm:text-right">
            <p className="app-kicker">
              {t.metrics.scope}: {activeConnectorSummary}
            </p>
            <p className="app-kicker">{t.metrics.lexical}: {lexicalEnabled ? t.lexicalOn : t.lexicalOff}</p>
          </div>
        </section>
      ) : null}

      <section>
        {isSearching ? (
          <div className="mb-4 flex items-center gap-2 rounded-xl border border-border/70 bg-background/80 px-4 py-3 text-sm text-muted-foreground shadow-[0_8px_20px_-18px_rgba(15,23,42,0.45)]">
            <LoaderCircle className="h-4 w-4 animate-spin" />
            <span>{t.loading.body}</span>
          </div>
        ) : null}
        {!data.attempted ? (
          <StateCard icon={Search} title={t.startStateTitle} body={t.startStateBody} />
        ) : data.noSourcesSelected ? (
          <StateCard icon={ShieldCheck} title={t.noSourcesTitle} body={t.noSourcesBody} />
        ) : !data.apiOnline ? (
          <StateCard icon={FileSearch} title={t.offlineTitle} body={t.offlineBody} />
        ) : data.results.length === 0 ? (
          <StateCard icon={SearchX} title={t.emptyTitle} body={t.emptyBody} />
        ) : (
          <div className="space-y-4">
            <CompactCitationList
              items={data.results.map((result) => ({
                id: result.citation.chunk_id,
                title: result.citation.title,
                secondaryText: result.citation.path ?? undefined,
                snippet: result.snippet,
                source: dictionary.connectorTypes[result.citation.connector_type],
                badgeValue: result.score,
                sourceUrl: result.citation.source_url,
                details: result.citation.path
                  ? [{ label: t.resultMeta.path, value: result.citation.path }]
                  : undefined,
              }))}
              badgeLabel={t.resultMeta.score}
            />
            {canLoadMore ? (
              <div className="flex justify-center">
                <Button
                  type="button"
                  variant="outline"
                  className="min-w-40"
                  onClick={handleLoadMore}
                  disabled={isLoadingMore}
                >
                  {isLoadingMore ? (
                    <>
                      <LoaderCircle className="mr-2 h-4 w-4 animate-spin" />
                      {t.loading.moreButton}
                    </>
                  ) : (
                    t.loadMore
                  )}
                </Button>
              </div>
            ) : null}
          </div>
        )}
      </section>
    </main>
    </div>
  );
}

function StateCard({
  icon: Icon,
  title,
  body,
}: {
  icon: typeof FileSearch;
  title: string;
  body: string;
}) {
  return (
      <div className="flex items-start gap-4 p-6 sm:gap-5 sm:p-7">
        <div className="app-icon-chip h-10 w-10 shrink-0 sm:h-11 sm:w-11">
          <Icon className="h-4 w-4" />
        </div>
        <div className="space-y-2 pt-0.5">
          <h2 className="text-xl font-semibold">{title}</h2>
          <p className="max-w-3xl text-sm leading-7 text-muted-foreground sm:max-w-4xl">{body}</p>
        </div>
      </div>
  );
}
