import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";

import { useAuthCredentialsVersion } from "@/lib/auth";
import { chatSettingsQueryOptions } from "@/lib/chat-settings-query";
import { type ChatLlmDebugRecord } from "@/lib/api";
import { useDevAuthActorId } from "@/lib/dev-auth";
import { useWebSearchPreference } from "@/lib/storage/preferences/web-search";
import { type UseChatPageResult } from "./chat-page-model";
import type { ChatRenderMessage } from "./chat-message-types";
import { useChatSubmission } from "./use-chat-submission";
import { useChatThreadState } from "./use-chat-thread-state";

export function useChatPage({
  dictionary,
  locale,
  search,
}: {
  dictionary: ReturnType<typeof import("@/lib/i18n").getDictionary>;
  locale: string;
  search: {
    thread?: string;
    message?: string;
    connectors?: string;
    lexical?: "on";
  };
}): UseChatPageResult {
  const chatCopy = dictionary.chatPage;
  const localeKey = locale === "de" ? "de" : "en";
  const devAuthActorId = useDevAuthActorId();
  const authCredentialsVersion = useAuthCredentialsVersion();
  const navigate = useNavigate();
  const [transientLlmDebug, setTransientLlmDebug] =
    useState<ChatLlmDebugRecord | null>(null);
  const activeSubmissionIdRef = useRef(0);
  const streamTimerRef = useRef<number | null>(null);
  const scrollFrameRef = useRef<number | null>(null);
  const composerShellRef = useRef<HTMLDivElement | null>(null);
  const messageInputRef = useRef<HTMLTextAreaElement | null>(null);
  const bottomAnchorRef = useRef<HTMLDivElement | null>(null);
  const initialOpenScrollPendingRef = useRef(true);
  const shouldStickToBottomRef = useRef(true);
  const forceScrollToBottomRef = useRef(false);
  const autoScrollBehaviorRef = useRef<ScrollBehavior>("auto");
  const {
    currentThread,
    data,
    message,
    renderThreadMessages,
    setData,
    setRenderThreadMessages,
    threadId,
    threadReady,
  } = useChatThreadState({
    authCredentialsVersion,
    devAuthActorId,
    search,
    setTransientLlmDebug,
  });
  const hasFocusedComposerRef = useRef(false);
  const previousThreadIdRef = useRef(threadId);
  const [draftMessage, setDraftMessage] = useState(message);
  const chatSettingsQuery = useQuery(chatSettingsQueryOptions());
  const chatSettings = chatSettingsQuery.data ?? {
    user_model_selection_enabled: false,
    default_model_key: null,
    available_models: [],
    general_web_search_supported: false,
  };
  const [selectedModelKey, setSelectedModelKey] = useState<string | null>(null);
  const [webSearchEnabled, setWebSearchEnabled] = useWebSearchPreference();
  const [optimisticMessages, setOptimisticMessages] = useState<
    ChatRenderMessage[]
  >([]);
  const [composerHeight, setComposerHeight] = useState(224);

  function clearStreamTimer() {
    if (streamTimerRef.current !== null && typeof window !== "undefined") {
      window.clearTimeout(streamTimerRef.current);
      streamTimerRef.current = null;
    }
  }

  function clearScrollFrame() {
    if (scrollFrameRef.current !== null && typeof window !== "undefined") {
      window.cancelAnimationFrame(scrollFrameRef.current);
      scrollFrameRef.current = null;
    }
  }

  function scrollToBottom(behavior: ScrollBehavior = "auto") {
    if (typeof window === "undefined") {
      return;
    }

    bottomAnchorRef.current?.scrollIntoView({
      behavior,
      block: "end",
    });
  }

  function requestAutoScroll(behavior: ScrollBehavior = "auto") {
    forceScrollToBottomRef.current = true;
    autoScrollBehaviorRef.current = behavior;

    if (typeof window === "undefined") {
      return;
    }

    clearScrollFrame();
    scrollFrameRef.current = window.requestAnimationFrame(() => {
      scrollToBottom(behavior);
      scrollFrameRef.current = null;
    });
  }

  useEffect(() => {
    setDraftMessage(message);
  }, [message, threadId]);

  useEffect(() => {
    initialOpenScrollPendingRef.current = true;
  }, [threadId]);

  useEffect(() => {
    if (
      !hasFocusedComposerRef.current ||
      previousThreadIdRef.current !== threadId
    ) {
      messageInputRef.current?.focus();
      hasFocusedComposerRef.current = true;
    }
    previousThreadIdRef.current = threadId;
  }, [threadId]);

  useEffect(() => {
    setSelectedModelKey(
      currentThread?.selectedModelKey ?? chatSettings.default_model_key,
    );
  }, [
    chatSettings.default_model_key,
    currentThread?.selectedModelKey,
    threadId,
  ]);

  useEffect(() => {
    return () => {
      activeSubmissionIdRef.current += 1;
      clearStreamTimer();
      clearScrollFrame();
    };
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }

    const updateStickiness = () => {
      const composerOffset = 320;
      const scrollingElement =
        document.scrollingElement ?? document.documentElement;
      const distanceFromBottom =
        scrollingElement.scrollHeight -
        (scrollingElement.scrollTop + window.innerHeight);
      shouldStickToBottomRef.current = distanceFromBottom <= composerOffset;
    };

    updateStickiness();
    window.addEventListener("scroll", updateStickiness, { passive: true });
    window.addEventListener("resize", updateStickiness);

    return () => {
      window.removeEventListener("scroll", updateStickiness);
      window.removeEventListener("resize", updateStickiness);
    };
  }, []);

  useLayoutEffect(() => {
    if (typeof window === "undefined") {
      return;
    }

    const composerShell = composerShellRef.current;
    if (!composerShell) {
      return;
    }

    const updateComposerHeight = () => {
      const nextHeight = Math.ceil(
        composerShell.getBoundingClientRect().height,
      );
      setComposerHeight((current) =>
        current === nextHeight ? current : nextHeight,
      );
    };

    updateComposerHeight();

    const observer = new ResizeObserver(() => {
      updateComposerHeight();
    });
    observer.observe(composerShell);
    window.addEventListener("resize", updateComposerHeight);

    return () => {
      observer.disconnect();
      window.removeEventListener("resize", updateComposerHeight);
    };
  }, []);

  const renderedMessages: ChatRenderMessage[] =
    renderThreadMessages.concat(optimisticMessages);
  const renderedMessagesWithDebug: ChatRenderMessage[] =
    transientLlmDebug && optimisticMessages.length === 0
      ? renderedMessages.map((message, index, messages) => {
          const lastAssistantIndex = messages
            .map((entry) => entry.role)
            .lastIndexOf("assistant");
          if (message.role !== "assistant" || index !== lastAssistantIndex) {
            return message;
          }
          return { ...message, llmDebug: transientLlmDebug };
        })
      : renderedMessages;
  const selectedModelSupportsWebSearch =
    (selectedModelKey
      ? chatSettings.available_models.find(
          (model) => model.key === selectedModelKey,
        )?.supports_web_search
      : undefined) ?? chatSettings.general_web_search_supported;

  useEffect(() => {
    if (!selectedModelSupportsWebSearch) {
      setWebSearchEnabled(false);
    }
  }, [selectedModelSupportsWebSearch, setWebSearchEnabled]);

  const { handleSubmit, submitPending } = useChatSubmission({
    activeSubmissionIdRef,
    clearStreamTimer,
    navigate,
    requestAutoScroll,
    setData,
    setDraftMessage,
    setOptimisticMessages,
    setRenderThreadMessages,
    selectedModelKey,
    webSearchEnabled,
    setTransientLlmDebug,
    threadId,
  });

  useLayoutEffect(() => {
    if (typeof window === "undefined") {
      return;
    }

    if (!threadReady || !initialOpenScrollPendingRef.current) {
      return;
    }

    const frameId = window.requestAnimationFrame(() => {
      shouldStickToBottomRef.current = true;
      scrollToBottom();
      initialOpenScrollPendingRef.current = false;
    });

    return () => {
      window.cancelAnimationFrame(frameId);
    };
  }, [threadId, threadReady]);

  useLayoutEffect(() => {
    if (typeof window === "undefined") {
      return;
    }

    const shouldAutoScroll =
      shouldStickToBottomRef.current || forceScrollToBottomRef.current;
    if (!shouldAutoScroll) {
      return;
    }

    const frameId = window.requestAnimationFrame(() => {
      const behavior = forceScrollToBottomRef.current
        ? autoScrollBehaviorRef.current
        : "auto";
      scrollToBottom(behavior);
      autoScrollBehaviorRef.current = "auto";
    });

    return () => {
      window.cancelAnimationFrame(frameId);
    };
  }, [
    renderedMessagesWithDebug.length,
    renderedMessagesWithDebug.at(-1)?.content,
    renderedMessagesWithDebug.at(-1)?.id,
    renderedMessagesWithDebug.at(-1)?.waiting,
  ]);

  useEffect(() => {
    if (submitPending) {
      forceScrollToBottomRef.current = true;
      return;
    }

    forceScrollToBottomRef.current = false;
  }, [submitPending]);

  function handleMessageKeyDown(
    event: React.KeyboardEvent<HTMLTextAreaElement>,
  ) {
    if (
      event.key !== "Enter" ||
      event.shiftKey ||
      event.nativeEvent.isComposing
    ) {
      return;
    }

    event.preventDefault();
    event.currentTarget.form?.requestSubmit();
  }

  return {
    composerHeight,
    composer: {
      composerShellRef,
      messageInputRef,
      draftMessage,
      webSearchEnabled,
      webSearchToggleDisabled: !selectedModelSupportsWebSearch,
      onMessageKeyDown: handleMessageKeyDown,
      onSubmit: handleSubmit,
      selectedModelKey,
      selectableModels: chatSettings.available_models,
      showModelSelector:
        chatSettings.user_model_selection_enabled &&
        chatSettings.available_models.length > 1,
      setDraftMessage,
      setWebSearchEnabled,
      setSelectedModelKey,
      submitPending,
    },
    conversation: {
      apiOnline: data.apiOnline,
      attempted: data.attempted,
      bottomAnchorRef,
      onScrollToBottom: requestAutoScroll,
      renderedMessages: renderedMessagesWithDebug,
    },
  };
}
