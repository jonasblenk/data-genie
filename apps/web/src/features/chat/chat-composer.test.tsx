import { createRef } from "react";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { getDictionary } from "@/lib/i18n";
import { ChatComposer } from "./chat-composer";
const englishDictionary = getDictionary("en");
afterEach(cleanup);
function buildModel(
  overrides?: Partial<Parameters<typeof ChatComposer>[0]["model"]>,
) {
  return {
    composerShellRef: createRef<HTMLDivElement>(),
    messageInputRef: createRef<HTMLTextAreaElement>(),
    draftMessage: "Where is the retry guide?",
    webSearchEnabled: false,
    webSearchToggleDisabled: false,
    onMessageKeyDown: vi.fn(),
    onSubmit: vi.fn(async (event?: React.FormEvent<HTMLFormElement>) => {
      event?.preventDefault();
    }),
    selectedModelKey: null,
    selectableModels: [],
    showModelSelector: false,
    setDraftMessage: vi.fn(),
    setWebSearchEnabled: vi.fn(),
    setSelectedModelKey: vi.fn(),
    submitPending: false,
    ...overrides,
  };
}

describe("ChatComposer", () => {
  it.each(["en", "de"])(
    "keeps the original composer and ordinary options in %s",
    async (locale) => {
      const dictionary = getDictionary(locale);
      const setWebSearchEnabled = vi.fn();
      const { container } = render(
        <ChatComposer
          dict={dictionary}
          locale={locale}
          model={buildModel({ setWebSearchEnabled })}
        />,
      );
      expect(container.querySelector("form")).toHaveClass("app-shell-card");
      expect(
        screen.getAllByRole("switch", {
          name: new RegExp(dictionary.chatPage.form.webSearchLabel, "i"),
        }),
      ).toHaveLength(1);
      await userEvent.click(
        screen.getAllByRole("switch", {
          name: new RegExp(dictionary.chatPage.form.webSearchLabel, "i"),
        })[0]!,
      );
      expect(setWebSearchEnabled).toHaveBeenCalledWith(true);
      expect(
        screen.queryByRole("switch", {
          name: new RegExp(dictionary.chatPage.form.companyDataLabel, "i"),
        }),
      ).not.toBeInTheDocument();
      document.documentElement.classList.add("dark");
      expect(screen.getByRole("textbox")).toBeInTheDocument();
      document.documentElement.classList.remove("dark");
    },
  );
  it("keeps model selection", () => {
    render(
      <ChatComposer
        dict={englishDictionary}
        locale="en"
        model={buildModel({
          showModelSelector: true,
          selectedModelKey: "openai:test",
          selectableModels: [
            {
              key: "openai:test",
              provider_id: "openai",
              label: "Test model",
              model_id: "test",
            },
          ],
        })}
      />,
    );
    expect(screen.getByText("Test model")).toBeInTheDocument();
  });
  it("disables sending while pending", () => {
    render(
      <ChatComposer
        dict={englishDictionary}
        locale="en"
        model={buildModel({ submitPending: true })}
      />,
    );
    for (const button of screen.getAllByRole("button", {
      name: englishDictionary.chatPage.form.submitAriaLabel,
    }))
      expect(button).toBeDisabled();
  });
});
