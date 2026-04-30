import type { ChatThreadMessageRecord } from "@/lib/api";

export type ChatRenderMessage = Omit<ChatThreadMessageRecord, "role"> & {
  role: "assistant" | "user";
  waiting?: boolean;
  transient?: boolean;
};