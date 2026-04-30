import { queryOptions } from "@tanstack/react-query";

import { listApprovalConnectors, listApprovals } from "@/lib/api";

export const approvalConnectorsQueryKey = ["approval-connectors"] as const;
export const approvalsQueryKey = ["approvals"] as const;

export function approvalConnectorsQueryOptions(input: {
  enabled: boolean;
}) {
  return queryOptions({
    queryKey: [...approvalConnectorsQueryKey, { enabled: input.enabled }] as const,
    queryFn: listApprovalConnectors,
    enabled: input.enabled,
  });
}

export function approvalsQueryOptions(input: {
  authCredentialsVersion: string | number;
  approvalIds: string[];
  devAuthActorId: string;
}) {
  return queryOptions({
    queryKey: [
      ...approvalsQueryKey,
      {
        authCredentialsVersion: input.authCredentialsVersion,
        approvalIds: input.approvalIds,
        devAuthActorId: input.devAuthActorId,
      },
    ] as const,
    queryFn: listApprovals,
    enabled: input.approvalIds.length > 0,
  });
}
