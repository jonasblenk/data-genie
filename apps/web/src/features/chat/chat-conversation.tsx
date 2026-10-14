import { MessageSquareText, Radar } from "lucide-react";
import type { Dictionary } from "@/lib/i18n";
import { ConversationState } from "./conversation/conversation-state";
import { AssistantMeta, MessageBubble } from "./message-rendering";
import type { useChatPage } from "./use-chat-page";
type ChatConversationModel = ReturnType<typeof useChatPage>["conversation"];
export function ChatConversation({
  model,
  dictionary,
}: {
  model: ChatConversationModel;
  dictionary: Dictionary;
  composerHeight?: number;
}) {
  const {
    apiOnline,
    attempted,
    bottomAnchorRef,
    renderedMessages,
    onScrollToBottom,
  } = model;
  const chatCopy = dictionary.chatPage;
  return (
    <div className="mx-auto flex w-full max-w-4xl flex-col gap-6">
      {renderedMessages.length === 0 ? (
        <ConversationState
          icon={!apiOnline && attempted ? MessageSquareText : Radar}
          title={
            !apiOnline && attempted
              ? chatCopy.offlineTitle
              : chatCopy.startStateTitle
          }
          body={
            !apiOnline && attempted
              ? chatCopy.offlineBody
              : chatCopy.startStateBody
          }
        />
      ) : (
        renderedMessages.map((entry, index) => (
          <MessageBubble
            key={entry.id}
            align={entry.role === "user" ? "end" : "start"}
            tone={entry.role === "user" ? "user" : "assistant"}
            body={entry.content}
            createdAt={entry.createdAt}
            waiting={entry.waiting}
            waitingLabel={chatCopy.waitingForAnswer}
            messageId={entry.id}
            citations={entry.role === "assistant" ? entry.citations : undefined}
            meta={
              entry.role === "assistant" && !entry.waiting ? (
                <AssistantMeta
                  messageId={entry.id}
                  citations={entry.citations}
                  toolCalls={[]}
                  debugData={entry.llmDebug}
                  data={{
                    generationProvider: entry.generationProvider,
                    generationModel: entry.generationModel,
                    generationUsage: entry.generationUsage,
                    responseDurationSeconds: entry.responseDurationSeconds,
                  }}
                  dictionary={dictionary}
                  onOpenLatestPanel={
                    index === renderedMessages.length - 1
                      ? () => onScrollToBottom?.("smooth")
                      : undefined
                  }
                />
              ) : undefined
            }
          />
        ))
      )}
      <div ref={bottomAnchorRef} />
    </div>
  );
}
