import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useEffect, useState } from "react";

import { refreshChatThreads, useChatThreads } from "@/lib/chat-threads";
import { getChatPreviewData } from "@/lib/api";
import { resolveConnectorSelection } from "@/lib/storage/preferences/connectors";

import {
  parseConnectorSelection,
  serializeConnectorSelection,
} from "./connector-selection";
import { initialChatData, toRenderableMessages } from "./chat-page-model";
import type { ChatRenderMessage } from "./chat-message-types";
import { chatThreadDetailQueryOptions } from "./chat-query";

export function useChatThreadState({
  authCredentialsVersion,
  devAuthActorId,
  search,
  setTransientLlmDebug,
}: {
  authCredentialsVersion: number | string;
  devAuthActorId: string;
  search: {
    thread?: string;
    message?: string;
    connectors?: string;
    lexical?: "on";
  };
  setTransientLlmDebug: React.Dispatch<React.SetStateAction<import("@/lib/api").ChatLlmDebugRecord | null>>;
}) {
  const navigate = useNavigate();
  const threads = useChatThreads();
  const threadId = search.thread?.trim() ?? "";
  const currentThread = threadId ? threads.find((entry) => entry.id === threadId) ?? null : null;
  const message = (search.message ?? "").trim();
  const chatMode = currentThread?.mode ?? "grounded";
  const connectorSelection = currentThread?.connectors ??
    (search.connectors ??
      serializeConnectorSelection(resolveConnectorSelection({ surface: "chat" })));
  const connectorTypes = parseConnectorSelection(connectorSelection);
  const connectorSelectionKey = serializeConnectorSelection(connectorTypes) ?? "__all__";
  const hasLegacyRouteState = Boolean(search.message || search.connectors);

  const [data, setData] = useState<Awaited<ReturnType<typeof getChatPreviewData>>>(initialChatData);
  const [renderThreadMessages, setRenderThreadMessages] = useState<ChatRenderMessage[]>([]);
  const [threadReady, setThreadReady] = useState(() => threadId.length === 0);
  const threadDetailQuery = useQuery(
    chatThreadDetailQueryOptions({
      authCredentialsVersion,
      devAuthActorId,
      threadId,
    }),
  );

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }

    let cancelled = false;

    const clearThreadFromRoute = () =>
      navigate({
        to: "/chat",
        search: {
          thread: undefined,
          message: undefined,
          connectors: undefined,
          lexical: search.lexical,
        },
        replace: true,
      });

    const clearLegacySearch = (nextThreadId?: string) =>
      navigate({
        to: "/chat",
        search: {
          thread: nextThreadId,
          message: undefined,
          connectors: undefined,
          lexical: search.lexical,
        },
        replace: true,
      });

    if (!threadId) {
      if (hasLegacyRouteState) {
        void clearThreadFromRoute();
      }
      return;
    }

    if (!currentThread) {
      void refreshChatThreads().then((refreshedThreads) => {
        if (cancelled) {
          return;
        }

        const resolvedThread = refreshedThreads.find((entry) => entry.id === threadId);
        if (!resolvedThread) {
          void clearThreadFromRoute();
          return;
        }

        if (hasLegacyRouteState) {
          void clearLegacySearch(threadId);
        }
      });
      return;
    }

    if (hasLegacyRouteState) {
      void clearLegacySearch(threadId);
    }

    return () => {
      cancelled = true;
    };
  }, [currentThread, hasLegacyRouteState, navigate, search.lexical, threadId]);

  useEffect(() => {
    setTransientLlmDebug(null);
  }, [setTransientLlmDebug, threadId]);

  useEffect(() => {
    if (!threadId) {
      setRenderThreadMessages([]);
      setData(initialChatData);
      setTransientLlmDebug(null);
      setThreadReady(true);
      return;
    }

    setThreadReady(false);

    if (threadDetailQuery.isError) {
      setRenderThreadMessages([]);
      setThreadReady(true);
      return;
    }

    if (!threadDetailQuery.data) {
      return;
    }

    const detail = threadDetailQuery.data;
    setRenderThreadMessages(toRenderableMessages(detail.messages));
    setData({
      ...initialChatData,
      apiOnline: true,
      attempted: detail.messages.length > 0,
      sessionId: detail.id,
      selectedModelKey: detail.selectedModelKey ?? null,
      chatMode: detail.mode,
      connectorTypes: parseConnectorSelection(detail.connectors),
      message: detail.messages.filter((entry) => entry.role === "user").at(-1)?.content ?? "",
    });
    setThreadReady(true);
  }, [setTransientLlmDebug, threadDetailQuery.data, threadDetailQuery.isError, threadId]);

  return {
    chatMode,
    connectorSelectionKey,
    connectorTypes,
    currentThread,
    data,
    message,
    renderThreadMessages,
    setData,
    setRenderThreadMessages,
    threadId,
    threadReady,
  };
}
