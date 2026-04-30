import { createFileRoute } from "@tanstack/react-router";

import { readOptionalSearchString, readSearchLiteral } from "@/lib/route-search";
import { ChatPage } from "@/src/features/chat/chat-page";
import { useCurrentLocale } from "@/lib/i18n";

type ChatRouteSearch = {
  thread?: string;
  message?: string;
  connectors?: string;
  lexical?: "on";
};

export const Route = createFileRoute("/(app)/chat")({
  validateSearch: (search: Record<string, unknown>): ChatRouteSearch => ({
    thread: readOptionalSearchString(search, "thread"),
    message: readOptionalSearchString(search, "message"),
    connectors: readOptionalSearchString(search, "connectors"),
    lexical: readSearchLiteral(search, "lexical", "on"),
  }),
  component: ChatRoute,
});

function ChatRoute() {
  const locale = useCurrentLocale();
  const search = Route.useSearch();
  return <ChatPage locale={locale} search={search} />;
}
