import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { getDictionary } from "@/lib/i18n";
import { ChatConversation } from "./chat-conversation";
afterEach(cleanup);
describe("ChatConversation", () => {
  it.each(["en", "de"])("keeps the conversation in %s", (locale) => {
    render(
      <ChatConversation
        dictionary={getDictionary(locale)}
        model={{
          apiOnline: true,
          attempted: true,
          renderedMessages: [
            {
              id: "reply",
              role: "assistant",
              content: "Hello **friend**",
              createdAt: new Date().toISOString(),
              citations: [],
              toolCalls: [],
              generationProvider: "openai",
              generationModel: "test-model",
              generationUsage: { total_tokens: 12 },
              responseDurationSeconds: 1,
            },
          ],
        }}
      />,
    );
    expect(
      screen.getByText("friend", { selector: "strong" }),
    ).toBeInTheDocument();
  });
});
