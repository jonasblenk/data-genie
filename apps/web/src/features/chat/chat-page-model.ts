import {
  getApiBaseUrl,
  type ApprovalConnectorRecord,
  getChatThreadDetail,
  type ChatLlmDebugRecord,
  type ChatMode,
  type SearchLanguage,
} from "@/lib/api";

import { allConnectorTypes, type VisibleConnectorType } from "./connector-selection";
import { type PendingActionPreview } from "./approvals/approval-helpers";
import type { ChatRenderMessage } from "./chat-message-types";

export const initialChatData = {
  apiBaseUrl: getApiBaseUrl(),
  apiOnline: true,
  attempted: false,
  sessionId: null,
  selectedModelKey: null,
  message: "",
  chatMode: "grounded" as ChatMode,
  connectorTypes: allConnectorTypes,
  noSourcesSelected: false,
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

type ChatDetailMessage = Awaited<ReturnType<typeof getChatThreadDetail>>["messages"][number];

function isRenderableMessage(message: ChatDetailMessage): message is ChatRenderMessage {
  return message.role === "assistant" || message.role === "user";
}

export function toRenderableMessages(messages: ChatDetailMessage[]): ChatRenderMessage[] {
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
    connectorSummary: string;
    draftMessage: string;
    lexicalEnabled: boolean;
    webSearchEnabled: boolean;
    webSearchToggleDisabled: boolean;
    onMessageKeyDown: (event: React.KeyboardEvent<HTMLTextAreaElement>) => void;
    onSubmit: (event: React.FormEvent<HTMLFormElement>) => Promise<void>;
    selectedChatMode: ChatMode;
    selectedConnectorTypes: VisibleConnectorType[];
    selectedModelKey: string | null;
    selectedSearchLanguages: SearchLanguage[];
    selectableModels: Array<{
      key: string;
      provider_id: string;
      label: string;
      model_id: string;
    }>;
    availableSearchLanguages: SearchLanguage[];
    showModelSelector: boolean;
    searchLanguageSummary: string;
    showSearchLanguageSelector: boolean;
    setDraftMessage: React.Dispatch<React.SetStateAction<string>>;
    setLexicalEnabled: React.Dispatch<React.SetStateAction<boolean>>;
    setWebSearchEnabled: React.Dispatch<React.SetStateAction<boolean>>;
    setSelectedModelKey: React.Dispatch<React.SetStateAction<string | null>>;
    setSelectedChatMode: React.Dispatch<React.SetStateAction<ChatMode>>;
    setSelectedConnectorTypes: React.Dispatch<React.SetStateAction<VisibleConnectorType[]>>;
    setSelectedSearchLanguages: React.Dispatch<React.SetStateAction<SearchLanguage[]>>;
    submitPending: boolean;
  };
  conversation: {
    approvalError: string | null;
    apiOnline: boolean;
    attempted: boolean;
    bottomAnchorRef?: React.RefObject<HTMLDivElement | null>;
    getApprovalPending: (previewKey: string) => boolean;
    getApprovalRecord: (previewKey: string) => import("@/lib/api").ApprovalRecord | null;
    noSourcesSelected: boolean;
    onConnectApprovalPlugin: () => Promise<void>;
    onApprovalDecision: (previewKey: string, action: "approve_execute" | "reject" | "execute", edits?: Record<string, string>) => Promise<void>;
    onCreateApproval: (previewKey: string, edits?: Record<string, string>) => Promise<void>;
    onScrollToBottom?: (behavior?: ScrollBehavior) => void;
    pendingActionPreviews: PendingActionPreview[];
    preferredApprovalConnector: ApprovalConnectorRecord | null;
    preferredApprovalConnectorName?: string;
    renderedMessages: ChatRenderMessage[];
  };
};
