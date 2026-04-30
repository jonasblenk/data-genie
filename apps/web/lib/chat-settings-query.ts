import { queryOptions } from "@tanstack/react-query";

import { getChatSettings } from "./api/chat-client";

export const chatSettingsQueryKey = ["chat-settings"] as const;

export function chatSettingsQueryOptions() {
  return queryOptions({
    queryKey: chatSettingsQueryKey,
    queryFn: getChatSettings,
  });
}
