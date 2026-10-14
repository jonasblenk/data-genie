import { useInfiniteQuery, type InfiniteData } from "@tanstack/react-query";

import { useAuthCredentialsVersion } from "@/lib/auth";
import { useDevAuthActorId } from "@/lib/dev-auth";
import {
  getLocalStorageItem,
  removeLocalStorageItem,
} from "@/lib/storage/browser-storage";
import { queryClient } from "@/lib/query-client";
import {
  createChatThread as createChatThreadRecord,
  deleteChatThread as deleteChatThreadRecord,
  listChatThreads,
  type ChatMode,
  type ChatThreadPageRecord,
  type ChatThreadRecord,
  updateChatThread as updateChatThreadRecord,
} from "@/lib/api";

export const chatThreadsStorageKey = "data-genie-chat-threads";
export const chatThreadsQueryKey = ["chat-threads"] as const;
const chatThreadsPageSize = 20;

type ChatThreadsInfiniteData = InfiniteData<ChatThreadPageRecord, unknown>;
type UseChatThreadsResult = ChatThreadRecord[] & {
  threads: ChatThreadRecord[];
  hasNextPage: boolean;
  isFetchingNextPage: boolean;
  fetchNextPage: () => Promise<unknown>;
  isLoading: boolean;
};

function sortThreads(threads: ChatThreadRecord[]) {
  return [...threads].sort(
    (left, right) => Date.parse(right.updatedAt) - Date.parse(left.updatedAt),
  );
}

function mergeUniqueThreads(threads: ChatThreadRecord[]) {
  return sortThreads(
    threads.filter(
      (thread, index, items) =>
        items.findIndex((candidate) => candidate.id === thread.id) === index,
    ),
  );
}

async function migrateLegacyLocalChatThreads() {
  const raw = getLocalStorageItem(chatThreadsStorageKey);
  if (!raw) {
    return;
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    removeLocalStorageItem(chatThreadsStorageKey);
    return;
  }

  if (!Array.isArray(parsed) || parsed.length === 0) {
    removeLocalStorageItem(chatThreadsStorageKey);
    return;
  }

  for (const entry of parsed) {
    if (!isLegacyChatThread(entry)) {
      continue;
    }
    await createChatThreadRecord({
      pseudoId: entry.pseudoId,
      message: entry.message,
      mode: entry.mode,
      connectors: entry.connectors,
      modelKey: null,
    });
  }

  removeLocalStorageItem(chatThreadsStorageKey);
}

function isLegacyChatThread(value: unknown): value is {
  pseudoId: string;
  message: string;
  mode?: ChatMode;
  connectors?: string;
} {
  if (!value || typeof value !== "object") {
    return false;
  }

  const candidate = value as {
    pseudoId?: unknown;
    message?: unknown;
    mode?: unknown;
    connectors?: unknown;
  };
  return (
    typeof candidate.pseudoId === "string" &&
    typeof candidate.message === "string" &&
    (candidate.mode === undefined ||
      candidate.mode === "general" ||
      candidate.mode === "general") &&
    (candidate.connectors === undefined ||
      typeof candidate.connectors === "string")
  );
}

async function fetchChatThreadsPage(cursor: string | null = null) {
  await migrateLegacyLocalChatThreads();
  return listChatThreads({ cursor, limit: chatThreadsPageSize });
}

function flattenChatThreadPages(data?: ChatThreadsInfiniteData | null) {
  if (!data) {
    return [];
  }

  return mergeUniqueThreads(data.pages.flatMap((page) => page.items));
}

function updateThreadPages(
  current: ChatThreadsInfiniteData | undefined,
  mutate: (threads: ChatThreadRecord[]) => ChatThreadRecord[],
): ChatThreadsInfiniteData {
  const threads = mutate(flattenChatThreadPages(current));
  const existingPages = current?.pages ?? [];
  const pageCount = Math.max(existingPages.length, 1);
  const chunks = Array.from({ length: pageCount }, (_, index) =>
    threads.slice(
      index * chatThreadsPageSize,
      (index + 1) * chatThreadsPageSize,
    ),
  );

  return {
    pageParams: current?.pageParams ?? [null],
    pages: chunks.map((items, index) => {
      const page = existingPages[index];
      return {
        items,
        nextCursor: page?.nextCursor ?? null,
        hasMore: page?.hasMore ?? false,
      };
    }),
  };
}

function setAllChatThreadQueries(
  updater: (
    current: ChatThreadsInfiniteData | undefined,
  ) => ChatThreadsInfiniteData,
) {
  queryClient.setQueriesData<ChatThreadsInfiniteData>(
    { queryKey: chatThreadsQueryKey },
    updater,
  );
}

export async function refreshChatThreads() {
  await queryClient.invalidateQueries({ queryKey: chatThreadsQueryKey });

  const activeCache = queryClient.getQueriesData<ChatThreadsInfiniteData>({
    queryKey: chatThreadsQueryKey,
  });
  const cachedPages = activeCache.find(
    ([, data]) => data && Array.isArray(data.pages),
  )?.[1];
  if (cachedPages) {
    return flattenChatThreadPages(cachedPages);
  }

  const firstPage = await fetchChatThreadsPage(null);
  const data: ChatThreadsInfiniteData = {
    pages: [firstPage],
    pageParams: [null],
  };
  setAllChatThreadQueries(() => data);
  return flattenChatThreadPages(data);
}

export async function createChatThread(seed?: {
  pseudoId?: string;
  message?: string;
  mode?: ChatMode;
  connectors?: string;
  modelKey?: string | null;
}) {
  const thread = await createChatThreadRecord(seed);
  setAllChatThreadQueries((current) =>
    updateThreadPages(current, (threads) => [
      thread,
      ...threads.filter((entry) => entry.id !== thread.id),
    ]),
  );
  return thread;
}

export async function updateChatThread(
  threadId: string,
  updates: {
    title?: string | null;
    message?: string;
    mode?: ChatMode;
    connectors?: string;
    modelKey?: string | null;
  },
) {
  const thread = await updateChatThreadRecord(threadId, updates);
  setAllChatThreadQueries((current) =>
    updateThreadPages(current, (threads) => [
      thread,
      ...threads.filter((entry) => entry.id !== thread.id),
    ]),
  );
  return thread;
}

export async function deleteChatThread(threadId: string) {
  await deleteChatThreadRecord(threadId);
  setAllChatThreadQueries((current) =>
    updateThreadPages(current, (threads) =>
      threads.filter((entry) => entry.id !== threadId),
    ),
  );
}

export function useChatThreads(): UseChatThreadsResult {
  const authCredentialsVersion = useAuthCredentialsVersion();
  const devAuthActorId = useDevAuthActorId();
  const query = useInfiniteQuery({
    queryKey: [
      ...chatThreadsQueryKey,
      { authCredentialsVersion, devAuthActorId },
    ] as const,
    queryFn: ({ pageParam }) => fetchChatThreadsPage(pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) =>
      lastPage.hasMore ? lastPage.nextCursor : undefined,
  });

  const threads = flattenChatThreadPages(query.data) as UseChatThreadsResult;
  threads.threads = threads;
  threads.hasNextPage = query.hasNextPage ?? false;
  threads.isFetchingNextPage = query.isFetchingNextPage;
  threads.fetchNextPage = async () => query.fetchNextPage();
  threads.isLoading = query.isLoading;
  return threads;
}
