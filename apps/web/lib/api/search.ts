import { apiJsonFetch, getApiBaseUrl } from "./core";
import type { ConnectorType, SearchResultRecord } from "./types";

export async function getSearchPageData({
  query,
  connectorTypes,
  limit = 10,
  lexicalEnabled = true,
}: {
  query: string;
  connectorTypes: ConnectorType[];
  limit?: number;
  lexicalEnabled?: boolean;
}) {
  const apiBaseUrl = getApiBaseUrl();
  const normalizedQuery = query.trim();

  if (!normalizedQuery) {
    return {
      apiBaseUrl,
      apiOnline: true,
      attempted: false,
      query: "",
      connectorTypes,
      noSourcesSelected: false,
      results: [] as SearchResultRecord[],
    };
  }

  if (connectorTypes.length === 0) {
    return {
      apiBaseUrl,
      apiOnline: true,
      attempted: true,
      query: normalizedQuery,
      connectorTypes,
      noSourcesSelected: true,
      results: [] as SearchResultRecord[],
    };
  }

  try {
    const payload = await apiJsonFetch<{
      query: string;
      results: SearchResultRecord[];
    }>("/api/retrieval/query", {
      method: "POST",
      cache: "no-store",
      body: {
        query: normalizedQuery,
        limit,
        connector_types: connectorTypes,
        lexical_enabled: lexicalEnabled,
      },
    }, "Search API is not available.");

    return {
      apiBaseUrl,
      apiOnline: true,
      attempted: true,
      query: payload.query,
      connectorTypes,
      noSourcesSelected: false,
      results: payload.results,
    };
  } catch {
    return {
      apiBaseUrl,
      apiOnline: false,
      attempted: true,
      query: normalizedQuery,
      connectorTypes,
      noSourcesSelected: false,
      results: [] as SearchResultRecord[],
    };
  }
}
