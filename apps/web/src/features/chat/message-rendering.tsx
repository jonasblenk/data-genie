import type { ReactNode } from "react";
import { Sparkles } from "lucide-react";

import type { ChatCitationRecord } from "@/lib/api";
import { getBrowserLocales } from "@/lib/utils";

import { AssistantMeta } from "./assistant-meta";
import { MarkdownMessage, splitStreamSegments } from "./markdown-message";

export { AssistantMeta, splitStreamSegments };
export type { ChatRenderMessage } from "./chat-message-types";

export function MessageBubble({
  align,
  tone,
  body,
  createdAt,
  waiting = false,
  waitingLabel,
  meta,
  messageId,
  citations,
}: {
  align: "start" | "end";
  tone: "assistant" | "user";
  body: string;
  createdAt: string;
  waiting?: boolean;
  waitingLabel?: string;
  meta?: ReactNode;
  messageId?: string;
  citations?: ChatCitationRecord[];
}) {
  const assistant = tone === "assistant";
  const articleClassName = assistant
    ? "w-full max-w-[52rem]"
    : "max-w-[42rem] rounded-l-xl rounded-r-none border-r-2 border-primary/50 bg-accent/50 px-5 py-3.5 text-right sm:px-6 sm:py-4";
  const bodyClassName = assistant ? "" : "text-foreground/85";
  const timestamp = !assistant ? formatMessageTimestamp(createdAt) : null;

  return (
    <div className={`animate-in fade-in slide-in-from-bottom-1 duration-200 ${align === "end" ? "flex justify-end" : "flex items-start gap-3"}`}>
      {assistant ? (
        <div
          className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-primary/15 ring-1 ring-primary/30"
          aria-hidden="true"
        >
          <Sparkles className="h-3.5 w-3.5 text-primary" />
        </div>
      ) : null}
      <article className={articleClassName}>
        <div className={bodyClassName}>
          {waiting ? (
            <WaitingAnswerIndicator label={waitingLabel ?? ""} />
          ) : (
            <MarkdownMessage body={body} citations={citations} messageId={messageId} />
          )}
        </div>
        {timestamp ? <p className="mt-2 text-xs text-muted-foreground/60">{timestamp}</p> : null}
        {meta ? <div className="mt-5 text-left">{meta}</div> : null}
      </article>
    </div>
  );
}

export function formatMessageTimestamp(timestamp: string) {
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) {
    return null;
  }

  return new Intl.DateTimeFormat(getBrowserLocales(), {
    hour: "numeric",
    minute: "2-digit",
    second: "2-digit",
  }).format(date);
}

function WaitingAnswerIndicator({ label }: { label: string }) {
  return (
    <div className="flex items-center gap-3 py-2 text-sm text-muted-foreground sm:text-base">
      <div className="flex items-center gap-1.5" aria-hidden="true">
        <span className="h-2 w-2 animate-bounce rounded-full bg-primary/60 [animation-delay:-0.3s]" />
        <span className="h-2 w-2 animate-bounce rounded-full bg-primary/70 [animation-delay:-0.15s]" />
        <span className="h-2 w-2 animate-bounce rounded-full bg-primary/80" />
      </div>
      <span>{label}</span>
    </div>
  );
}
