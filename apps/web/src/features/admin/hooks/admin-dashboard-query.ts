import { queryOptions } from "@tanstack/react-query";

import { getConnectorDashboardData } from "@/lib/api";

export const adminDashboardQueryKey = ["admin-dashboard"] as const;

export function adminDashboardQueryOptions(input: {
  authCredentialsVersion: string | number;
  devAuthActorId: string;
}) {
  return queryOptions({
    queryKey: [...adminDashboardQueryKey, input] as const,
    queryFn: getConnectorDashboardData,
  });
}
