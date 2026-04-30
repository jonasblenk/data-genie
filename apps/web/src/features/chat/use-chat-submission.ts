import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { NavigateFn } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";

import {
  getChatPreviewData,
  getChatThreadDetail,
  streamChatPreviewData,
  type ChatLlmDebugRecord,
  type ChatMode,
  type SearchLanguage,
  type ChatToolCallRecord,
} from "@/lib/api";
import {
  createChatThread,
  refreshChatThreads,
  updateChatThread,
} from "@/lib/chat-threads";

import {
  parseChatMode,
  parseConnectorSelectionFromFormData,
  serializeConnectorSelection,
} from "./connector-selection";
import { toRenderableMessages } from "./chat-page-model";
import {
  createOptimisticMessages,
  mapStreamToolCallRecord,
  readStreamCompletionState,
  upsertToolCall,
} from "./chat-submit-helpers";
import type { ChatRenderMessage } from "./chat-message-types";
import { chatThreadDetailQueryKey } from "./chat-query";

type SubmitChatMutationResult = {
  nextData: Awaited<ReturnType<typeof getChatPreviewData>>;
  nextDetail: Awaited<ReturnType<typeof getChatThreadDetail>>;
  nextThread: Awaited<ReturnType<typeof createChatThread>>;
  submissionId: number;
} | null;

export function useChatSubmission({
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
}: {
  activeSubmissionIdRef: React.MutableRefObject<number>;
  clearStreamTimer: () => void;
  navigate: NavigateFn;
  requestAutoScroll: (behavior?: ScrollBehavior) => void;
  setApprovalError: React.Dispatch<React.SetStateAction<string | null>>;
  setData: React.Dispatch<React.SetStateAction<Awaited<ReturnType<typeof getChatPreviewData>>>>;
  setDraftMessage: React.Dispatch<React.SetStateAction<string>>;
  setOptimisticMessages: React.Dispatch<React.SetStateAction<ChatRenderMessage[]>>;
  setRenderThreadMessages: React.Dispatch<React.SetStateAction<ChatRenderMessage[]>>;
  selectedModelKey: string | null;
  selectedSearchLanguages: SearchLanguage[];
  lexicalEnabled: boolean;
  webSearchEnabled: boolean;
  setTransientLlmDebug: React.Dispatch<React.SetStateAction<ChatLlmDebugRecord | null>>;
  threadId: string;
}) {
  const queryClient = useQueryClient();
  const activeSubmissionThreadIdRef = useRef<string | null>(null);
  const [submitPending, setSubmitPending] = useState(false);

  useEffect(() => {
    const activeSubmissionThreadId = activeSubmissionThreadIdRef.current;
    if (!activeSubmissionThreadId || threadId === activeSubmissionThreadId) {
      return;
    }

    activeSubmissionIdRef.current += 1;
    activeSubmissionThreadIdRef.current = null;
    setApprovalError(null);
    setData((current) => ({ ...current, llmDebug: null }));
    setOptimisticMessages([]);
    setTransientLlmDebug(null);
    clearStreamTimer();
    setSubmitPending(false);
  }, [
    activeSubmissionIdRef,
    clearStreamTimer,
    setApprovalError,
    setData,
    setOptimisticMessages,
    setTransientLlmDebug,
    threadId,
  ]);

  const submitMutation = useMutation<
    SubmitChatMutationResult,
    Error,
    {
      nextChatMode: ChatMode;
      nextConnectors: ReturnType<typeof parseConnectorSelectionFromFormData>;
      nextLexicalEnabled: boolean;
      nextMessage: string;
      submissionId: number;
    }
  >({
    mutationFn: async ({
      nextChatMode,
      nextConnectors,
      nextLexicalEnabled,
      nextMessage,
      submissionId,
    }) => {
      const nextConnectorSelection =
        nextChatMode === "general" ? undefined : serializeConnectorSelection(nextConnectors);
      const nextThread = await (
        threadId.length > 0
          ? updateChatThread(threadId, {
              message: "",
              mode: nextChatMode,
              connectors: nextConnectorSelection,
              modelKey: selectedModelKey,
            })
          : createChatThread({
              mode: nextChatMode,
              connectors: nextConnectorSelection,
              modelKey: selectedModelKey,
            })
      );

      const { optimisticAssistantMessage, optimisticUserMessage } =
        createOptimisticMessages(submissionId, nextMessage);

      if (activeSubmissionIdRef.current !== submissionId) {
        return null;
      }

      activeSubmissionThreadIdRef.current = nextThread.id;

      void navigate({
        to: "/chat",
        search: {
          thread: nextThread.id,
          message: undefined,
          connectors: undefined,
          lexical: nextLexicalEnabled ? "on" : undefined,
        },
        replace: !threadId,
      });

      const streamConnectorTypes = nextChatMode === "general" ? [] : nextConnectors;
      let streamedAnswer = "";
      let streamedToolCalls: ChatToolCallRecord[] = [];
      let streamedCitations = optimisticAssistantMessage.citations;
      let streamedGenerationProvider: string | null = null;
      let streamedGenerationModel: string | null = null;
      let streamedGenerationUsage: { total_tokens?: number } | null = null;
      let streamedLlmDebug: ChatLlmDebugRecord | undefined = undefined;
      let streamedResponseDuration: number | null = null;

      const pushOptimisticAssistant = () => {
        const nextAssistantMessage: ChatRenderMessage = {
          ...optimisticAssistantMessage,
          content: streamedAnswer,
          citations: streamedCitations,
          toolCalls: streamedToolCalls,
          generationProvider: streamedGenerationProvider,
          generationModel: streamedGenerationModel,
          generationUsage: streamedGenerationUsage,
          llmDebug: streamedLlmDebug,
          responseDurationSeconds: streamedResponseDuration,
          waiting: streamedAnswer.length === 0,
        };
        setOptimisticMessages([optimisticUserMessage, nextAssistantMessage]);
        requestAutoScroll();
      };

      let nextData;
      try {
        nextData = await streamChatPreviewData({
          sessionId: nextThread.id,
          message: nextMessage,
          chatMode: nextChatMode,
          connectorTypes: streamConnectorTypes,
          searchLanguages: selectedSearchLanguages,
          lexicalEnabled: nextLexicalEnabled,
          webSearchEnabled,
          modelKey: selectedModelKey,
          onEvent: (streamEvent) => {
            if (activeSubmissionIdRef.current !== submissionId) {
              return;
            }

            if (
              streamEvent.event === "tool.call.started" ||
              streamEvent.event === "tool.call.completed" ||
              streamEvent.event === "tool.call.failed"
            ) {
              streamedToolCalls = upsertToolCall(
                streamedToolCalls,
                mapStreamToolCallRecord(streamEvent.data),
              );
              pushOptimisticAssistant();
              return;
            }

            if (streamEvent.event === "answer.chunk") {
              if (typeof streamEvent.data.content === "string") {
                streamedAnswer += streamEvent.data.content;
                pushOptimisticAssistant();
              }
              return;
            }

            if (
              streamEvent.event === "answer.completed" ||
              streamEvent.event === "run.completed"
            ) {
              ({
                streamedAnswer,
                streamedCitations,
                streamedToolCalls,
                streamedGenerationProvider,
                streamedGenerationModel,
                streamedGenerationUsage,
                streamedLlmDebug,
                streamedResponseDuration,
              } = readStreamCompletionState({
                payload: streamEvent.data,
                streamedAnswer,
                streamedCitations,
                streamedGenerationModel,
                streamedGenerationProvider,
                streamedGenerationUsage,
                streamedLlmDebug,
                streamedResponseDuration,
                streamedToolCalls,
              }));
              pushOptimisticAssistant();
            }
          },
        });
      } catch {
        nextData = await getChatPreviewData({
          sessionId: nextThread.id,
          message: nextMessage,
          chatMode: nextChatMode,
          connectorTypes: streamConnectorTypes,
          searchLanguages: selectedSearchLanguages,
          lexicalEnabled: nextLexicalEnabled,
          webSearchEnabled,
          modelKey: selectedModelKey,
        });
      }

      if (!nextData.answer) {
        const nextDetail = await getChatThreadDetail(nextThread.id);
        await refreshChatThreads();
        return { nextData, nextDetail, nextThread, submissionId };
      }

      const nextDetail = await getChatThreadDetail(nextThread.id);
      await refreshChatThreads();
      return { nextData, nextDetail, nextThread, submissionId };
    },
    onSuccess: (result) => {
      if (!result) {
        return;
      }

      const { nextData, nextDetail, nextThread, submissionId } = result;
      queryClient.setQueriesData({ queryKey: chatThreadDetailQueryKey(nextThread.id) }, nextDetail);

      if (activeSubmissionIdRef.current !== submissionId) {
        return;
      }

      setData(nextData);
      setTransientLlmDebug(nextData.llmDebug);
      setRenderThreadMessages(toRenderableMessages(nextDetail.messages));
      setOptimisticMessages([]);
    },
    onSettled: (_data, _error, variables) => {
      if (activeSubmissionIdRef.current === variables.submissionId) {
        activeSubmissionThreadIdRef.current = null;
        clearStreamTimer();
        setSubmitPending(false);
      }
    },
  });

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (submitPending) {
      return;
    }

    const formData = new FormData(event.currentTarget);
    const nextMessage = String(formData.get("message") ?? "").trim();
    if (!nextMessage) {
      return;
    }
    const nextChatMode = parseChatMode(String(formData.get("chatMode") ?? ""));
    const nextConnectors = parseConnectorSelectionFromFormData(formData.getAll("connector"));
    setDraftMessage("");
    setApprovalError(null);
    setTransientLlmDebug(null);
    clearStreamTimer();

    const submissionId = activeSubmissionIdRef.current + 1;
    activeSubmissionIdRef.current = submissionId;
    activeSubmissionThreadIdRef.current = threadId || null;
    setSubmitPending(true);

    const { optimisticAssistantMessage, optimisticUserMessage } =
      createOptimisticMessages(submissionId, nextMessage);
    setOptimisticMessages([optimisticUserMessage, optimisticAssistantMessage]);
    requestAutoScroll("smooth");

    try {
      await submitMutation.mutateAsync({
        nextChatMode,
        nextConnectors,
        nextLexicalEnabled: lexicalEnabled,
        nextMessage,
        submissionId,
      });
    } catch {
      if (activeSubmissionIdRef.current === submissionId) {
        activeSubmissionThreadIdRef.current = null;
        setOptimisticMessages([]);
        setSubmitPending(false);
      }
    }
  }

  return {
    handleSubmit,
    submitPending,
  };
}
