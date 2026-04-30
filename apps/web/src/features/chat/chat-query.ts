import { queryOptions } from "@tanstack/react-query";

import { getChatThreadDetail } from "@/lib/api";

export const chatThreadDetailQueryKey = (threadId: string) => ["chat-thread-detail", threadId] as const;

export function chatThreadDetailQueryOptions(input: {
  authCredentialsVersion: string | number;
  devAuthActorId: string;
  threadId: string;
}) {
  return queryOptions({
    queryKey: [
      ...chatThreadDetailQueryKey(input.threadId),
      {
        authCredentialsVersion: input.authCredentialsVersion,
        devAuthActorId: input.devAuthActorId,
      },
    ] as const,
    queryFn: () => getChatThreadDetail(input.threadId),
    enabled: input.threadId.trim().length > 0,
  });
}
