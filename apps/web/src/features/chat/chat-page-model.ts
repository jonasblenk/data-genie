import {
  getApiBaseUrl,
  getChatThreadDetail,
  type ChatLlmDebugRecord,
  type ChatMode,
} from "@/lib/api";

import type { ChatRenderMessage } from "./chat-message-types";

export const initialChatData = {
  apiBaseUrl: getApiBaseUrl(),
  apiOnline: true,
  attempted: false,
  sessionId: null,
  selectedModelKey: null,
  message: "",
  chatMode: "general" as ChatMode,
  answer: "",
  answerMode: "idle",
  generationProvider: null,
  generationModel: null,
  generationUsage: null,
  generationError: null,
  llmDebug: null as ChatLlmDebugRecord | null,
  citations: [],
  toolCalls: [],
  responseDurationSeconds: null,
};

type ChatDetailMessage = Awaited<
  ReturnType<typeof getChatThreadDetail>
>["messages"][number];

function isRenderableMessage(
  message: ChatDetailMessage,
): message is ChatRenderMessage {
  return message.role === "assistant" || message.role === "user";
}

export function toRenderableMessages(
  messages: ChatDetailMessage[],
): ChatRenderMessage[] {
  const rendered: ChatRenderMessage[] = [];

  for (const message of messages) {
    if (isRenderableMessage(message)) {
      rendered.push(message);
    }
  }

  return rendered;
}

export type UseChatPageResult = {
  composerHeight: number;
  composer: {
    composerShellRef: React.RefObject<HTMLDivElement | null>;
    messageInputRef: React.RefObject<HTMLTextAreaElement | null>;
    draftMessage: string;
    webSearchEnabled: boolean;
    webSearchToggleDisabled: boolean;
    onMessageKeyDown: (event: React.KeyboardEvent<HTMLTextAreaElement>) => void;
    onSubmit: (event: React.FormEvent<HTMLFormElement>) => Promise<void>;
    selectedModelKey: string | null;
    selectableModels: Array<{
      key: string;
      provider_id: string;
      label: string;
      model_id: string;
    }>;
    showModelSelector: boolean;
    setDraftMessage: React.Dispatch<React.SetStateAction<string>>;
    setWebSearchEnabled: React.Dispatch<React.SetStateAction<boolean>>;
    setSelectedModelKey: React.Dispatch<React.SetStateAction<string | null>>;
    submitPending: boolean;
  };
  conversation: {
    apiOnline: boolean;
    attempted: boolean;
    bottomAnchorRef?: React.RefObject<HTMLDivElement | null>;
    onScrollToBottom?: (behavior?: ScrollBehavior) => void;
    renderedMessages: ChatRenderMessage[];
  };
};
