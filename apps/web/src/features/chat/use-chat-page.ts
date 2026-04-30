import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";

import { useAuthCredentialsVersion } from "@/lib/auth";
import { chatSettingsQueryOptions } from "@/lib/chat-settings-query";
import {
  type ChatLlmDebugRecord,
  type ChatMode,
  type SearchLanguage,
  type SearchLanguageSettingsRecord,
} from "@/lib/api";
import { useDevAuthActorId } from "@/lib/dev-auth";
import {
  PreferenceSurface,
  resolveLexicalPreference,
  useLexicalPreference,
} from "@/lib/storage/preferences/lexical";
import { searchLanguageSettingsQueryOptions } from "@/lib/search-language-query";
import {
  useWebSearchPreference,
} from "@/lib/storage/preferences/web-search";
import {
  formatSearchLanguageSummary,
  resolveSearchLanguages,
} from "@/lib/search-language-utils";
import { getStoredSearchLanguagePreference, persistSearchLanguages } from "@/lib/storage/preferences/search-languages";
import { SEARCH_LANGUAGE_CATALOG } from "@data-genie/shared";
import {
  persistConnectorSelection,
} from "@/lib/storage/preferences/connectors";

import {
  formatConnectorSummary,
  type VisibleConnectorType,
} from "./connector-selection";
import {
  buildPendingActionPreviews,
} from "./approvals/approval-helpers";
import { type UseChatPageResult } from "./chat-page-model";
import type { ChatRenderMessage } from "./chat-message-types";
import { useChatApprovals } from "./use-chat-approvals";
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
  const [transientLlmDebug, setTransientLlmDebug] = useState<ChatLlmDebugRecord | null>(null);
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
  } = useChatThreadState({
    authCredentialsVersion,
    devAuthActorId,
    search,
    setTransientLlmDebug,
  });
  const hasFocusedComposerRef = useRef(false);
  const previousThreadIdRef = useRef(threadId);
  const [draftMessage, setDraftMessage] = useState(message);
  const [selectedChatMode, setSelectedChatMode] = useState<ChatMode>(chatMode);
  const [selectedConnectorTypes, setSelectedConnectorTypes] = useState<VisibleConnectorType[]>(connectorTypes);
  const chatSettingsQuery = useQuery(chatSettingsQueryOptions());
  const searchLanguageSettingsQuery = useQuery(searchLanguageSettingsQueryOptions());
  const searchLanguageSettings = (searchLanguageSettingsQuery.data ?? {
    available_search_languages: SEARCH_LANGUAGE_CATALOG.map((entry) => entry.id) as SearchLanguage[],
    default_search_languages: ["en", "de"] as SearchLanguage[],
  }) satisfies SearchLanguageSettingsRecord;
  const [selectedSearchLanguages, setSelectedSearchLanguages] = useState<SearchLanguage[]>(() => {
    const storedPreference = getStoredSearchLanguagePreference("chat");
    return storedPreference.explicit && storedPreference.languageIds.length > 0
      ? (storedPreference.languageIds as SearchLanguage[])
      : searchLanguageSettings.default_search_languages;
  });
  const chatSettings = chatSettingsQuery.data ?? {
    user_model_selection_enabled: false,
    default_model_key: null,
    available_models: [],
    general_web_search_supported: false,
  };
  const [selectedModelKey, setSelectedModelKey] = useState<string | null>(null);
  const [storedLexicalEnabled, setStoredLexicalEnabled] = useLexicalPreference(PreferenceSurface.Chat);
  const [webSearchEnabled, setWebSearchEnabled] = useWebSearchPreference();
  const [lexicalEnabled, setLexicalEnabled] = useState(() =>
    resolveLexicalPreference({
      surface: PreferenceSurface.Chat,
      override: search.lexical,
    }),
  );
  const [optimisticMessages, setOptimisticMessages] = useState<ChatRenderMessage[]>([]);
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
    if (!hasFocusedComposerRef.current || previousThreadIdRef.current !== threadId) {
      messageInputRef.current?.focus();
      hasFocusedComposerRef.current = true;
    }
    previousThreadIdRef.current = threadId;
  }, [threadId]);

  useEffect(() => {
    setSelectedChatMode(chatMode);
  }, [chatMode, threadId]);

  useEffect(() => {
    setSelectedConnectorTypes(connectorTypes);
  }, [connectorSelectionKey]);

  useEffect(() => {
    setSelectedModelKey(currentThread?.selectedModelKey ?? chatSettings.default_model_key);
  }, [chatSettings.default_model_key, currentThread?.selectedModelKey, threadId]);

  useEffect(() => {
    if (!searchLanguageSettingsQuery.data) {
      return;
    }

    const resolved = resolveSearchLanguages({
      availableLanguageIds: searchLanguageSettings.available_search_languages,
      defaultLanguageIds: searchLanguageSettings.default_search_languages,
      requestedLanguageIds: getStoredSearchLanguagePreference("chat").explicit
        ? getStoredSearchLanguagePreference("chat").languageIds
        : undefined,
    });
    setSelectedSearchLanguages(resolved);
  }, [
    searchLanguageSettingsQuery.data,
    searchLanguageSettings.available_search_languages,
    searchLanguageSettings.default_search_languages,
  ]);

  useEffect(() => {
    setLexicalEnabled(
      resolveLexicalPreference({
        surface: PreferenceSurface.Chat,
        override: search.lexical,
      }),
    );
  }, [search.lexical, storedLexicalEnabled]);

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
      const scrollingElement = document.scrollingElement ?? document.documentElement;
      const distanceFromBottom =
        scrollingElement.scrollHeight - (scrollingElement.scrollTop + window.innerHeight);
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
      const nextHeight = Math.ceil(composerShell.getBoundingClientRect().height);
      setComposerHeight((current) => (current === nextHeight ? current : nextHeight));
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

  const renderedMessages: ChatRenderMessage[] = renderThreadMessages.concat(optimisticMessages);
  const renderedMessagesWithDebug: ChatRenderMessage[] =
    transientLlmDebug && optimisticMessages.length === 0
      ? renderedMessages.map((message, index, messages) => {
        const lastAssistantIndex = messages.map((entry) => entry.role).lastIndexOf("assistant");
        if (message.role !== "assistant" || index !== lastAssistantIndex) {
          return message;
        }
        return { ...message, llmDebug: transientLlmDebug };
      })
      : renderedMessages;
  const connectorSummary = formatConnectorSummary({
    connectorTypes: selectedConnectorTypes,
    connectorAllLabel: chatCopy.form.connectorAll,
    connectorNoneLabel: chatCopy.form.connectorNone,
    connectorTypeLabels: dictionary.connectorTypes,
  });
  const searchLanguageSummary = formatSearchLanguageSummary({
    languageIds: selectedSearchLanguages,
    locale: localeKey,
    allLabel: chatCopy.form.searchLanguageAll,
    noneLabel: chatCopy.form.searchLanguageNone,
    availableLanguageIds: searchLanguageSettings.available_search_languages,
  });

  const pendingActionPreviews =
    chatMode === "grounded"
      ? buildPendingActionPreviews(renderedMessagesWithDebug, chatCopy)
      : [];
  const selectedModelSupportsWebSearch =
    (selectedModelKey
      ? chatSettings.available_models.find((model) => model.key === selectedModelKey)?.supports_web_search
      : undefined) ??
    chatSettings.general_web_search_supported;

  useEffect(() => {
    if (!selectedModelSupportsWebSearch) {
      setWebSearchEnabled(false);
    }
  }, [selectedModelSupportsWebSearch, setWebSearchEnabled]);

  const {
    approvalError,
    getApprovalPending,
    getApprovalRecord,
    onConnectApprovalPlugin,
    onApprovalDecision: handleApprovalDecision,
    onCreateApproval: handleCreateApproval,
    preferredApprovalConnector,
    setApprovalError,
  } = useChatApprovals({
    authCredentialsVersion,
    fallbackCurrentThreadApprovalId: currentThread?.approvalId,
    devAuthActorId,
    pendingActionPreviews,
    threadId,
    chatCopy,
  });
  const { handleSubmit, submitPending } = useChatSubmission({
    activeSubmissionIdRef,
    clearStreamTimer,
    navigate,
    requestAutoScroll,
    setApprovalError,
    setData,
    setDraftMessage,
    setOptimisticMessages,
    setRenderThreadMessages,
    selectedModelKey,
    selectedSearchLanguages,
    lexicalEnabled,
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

    const shouldAutoScroll = shouldStickToBottomRef.current || forceScrollToBottomRef.current;
    if (!shouldAutoScroll) {
      return;
    }

    const frameId = window.requestAnimationFrame(() => {
      const behavior = forceScrollToBottomRef.current ? autoScrollBehaviorRef.current : "auto";
      scrollToBottom(behavior);
      autoScrollBehaviorRef.current = "auto";
    });

    return () => {
      window.cancelAnimationFrame(frameId);
    };
  }, [
    approvalError,
    pendingActionPreviews.length,
    pendingActionPreviews.map((preview) => {
      const approval = getApprovalRecord(preview.key);
      return `${preview.key}:${approval?.id ?? "none"}:${approval?.status ?? "none"}`;
    }).join("|"),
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

  function handleMessageKeyDown(event: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) {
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
      connectorSummary,
      draftMessage,
      lexicalEnabled,
      webSearchEnabled,
      webSearchToggleDisabled: !selectedModelSupportsWebSearch,
      onMessageKeyDown: handleMessageKeyDown,
      onSubmit: handleSubmit,
      selectedChatMode,
      selectedConnectorTypes,
      selectedModelKey,
      selectedSearchLanguages,
      selectableModels: chatSettings.available_models,
      availableSearchLanguages: searchLanguageSettings.available_search_languages,
      searchLanguageSummary,
      showModelSelector:
        chatSettings.user_model_selection_enabled && chatSettings.available_models.length > 1,
      showSearchLanguageSelector: searchLanguageSettings.available_search_languages.length > 0,
      setDraftMessage,
      setLexicalEnabled: (value) => {
        setLexicalEnabled((current) => {
          const nextValue = typeof value === "function" ? value(current) : value;
          setStoredLexicalEnabled(nextValue);
          return nextValue;
        });
      },
      setWebSearchEnabled,
      setSelectedModelKey,
      setSelectedChatMode,
      setSelectedConnectorTypes: (value) => {
        setSelectedConnectorTypes((current) => {
          const nextValue = typeof value === "function" ? value(current) : value;
          persistConnectorSelection("chat", nextValue);
          return nextValue;
        });
      },
      setSelectedSearchLanguages: (value) => {
        setSelectedSearchLanguages((current) => {
          const nextValue = typeof value === "function" ? value(current) : value;
          const resolved = resolveSearchLanguages({
            availableLanguageIds: searchLanguageSettings.available_search_languages,
            defaultLanguageIds: searchLanguageSettings.default_search_languages,
            requestedLanguageIds: nextValue,
          });
          persistSearchLanguages("chat", resolved);
          return resolved;
        });
      },
      submitPending,
    },
    conversation: {
      approvalError,
      apiOnline: data.apiOnline,
      attempted: data.attempted,
      bottomAnchorRef,
      getApprovalPending,
      getApprovalRecord,
      noSourcesSelected: data.noSourcesSelected,
      onConnectApprovalPlugin,
      onApprovalDecision: handleApprovalDecision,
      onCreateApproval: handleCreateApproval,
      onScrollToBottom: requestAutoScroll,
      pendingActionPreviews,
      preferredApprovalConnector,
      preferredApprovalConnectorName: preferredApprovalConnector?.name,
      renderedMessages: renderedMessagesWithDebug,
    },
  };
}
