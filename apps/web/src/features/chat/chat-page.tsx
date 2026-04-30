import { getDictionary, resolveLocale } from "@/lib/i18n";

import { ChatComposer } from "./chat-composer";
import { ChatConversation } from "./chat-conversation";
import { useChatPage } from "./use-chat-page";

export function ChatPage({
  locale,
  search,
}: {
  locale: string;
  search: {
    thread?: string;
    message?: string;
    connectors?: string;
    lexical?: "on";
  };
}) {
  const resolvedLocale = resolveLocale(locale);
  const dictionary = getDictionary(resolvedLocale);
  const { composerHeight, composer, conversation } = useChatPage({
    dictionary,
    locale: resolvedLocale,
    search,
  });

  return (
    <main className="min-h-screen overflow-x-hidden px-2 pt-4 sm:px-6 sm:pt-8 lg:px-8">
      <div className="mx-auto flex w-full max-w-6xl flex-col">
        <section style={{ paddingBottom: `${composerHeight + 32}px` }}>
          <ChatConversation model={conversation} dictionary={dictionary} composerHeight={composerHeight} />
        </section>

        <section
          className="fixed bottom-2 right-0 z-20 px-2 sm:bottom-4 sm:px-6 lg:px-8"
          style={{
            left: "var(--dg-shell-content-inset, 0px)",
            paddingBottom: "max(0.5rem, env(safe-area-inset-bottom, 0px))",
          }}
        >
          <div className="mx-auto w-full max-w-6xl">
            <div className="mx-auto w-full max-w-4xl">
              <ChatComposer model={composer} dict={dictionary} locale={resolvedLocale} />
            </div>
          </div>
        </section>
      </div>
    </main>
  );
}
