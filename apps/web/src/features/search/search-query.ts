import { queryOptions } from "@tanstack/react-query";

import { getSearchPageData } from "@/lib/api";
import type { ConnectorType } from "@/lib/api";

export function searchPageQueryOptions(input: {
  authCredentialsVersion: string | number;
  connectorTypes: ConnectorType[];
  devAuthActorId: string;
  lexicalEnabled: boolean;
  limit: number;
  query: string;
}) {
  return queryOptions({
    queryKey: [
      "search-page",
      {
        authCredentialsVersion: input.authCredentialsVersion,
        connectorTypes: input.connectorTypes,
        devAuthActorId: input.devAuthActorId,
        lexicalEnabled: input.lexicalEnabled,
        limit: input.limit,
        query: input.query,
      },
    ] as const,
    queryFn: () =>
      getSearchPageData({
        query: input.query,
        connectorTypes: input.connectorTypes,
        limit: input.limit,
        lexicalEnabled: input.lexicalEnabled,
      }),
    placeholderData: (previousData) => previousData,
  });
}
