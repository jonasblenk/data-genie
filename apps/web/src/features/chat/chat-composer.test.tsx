import { createRef } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { getDictionary } from "@/lib/i18n";

import { ChatComposer } from "./chat-composer";
import type { VisibleConnectorType } from "./connector-selection";
import type { SearchLanguage } from "@/lib/api";

const englishDictionary = getDictionary("en");
const germanDictionary = getDictionary("de");

function buildModel(overrides?: Partial<Parameters<typeof ChatComposer>[0]["model"]>) {
  return {
    composerShellRef: createRef<HTMLDivElement>(),
    messageInputRef: createRef<HTMLTextAreaElement>(),
    connectorSummary: englishDictionary.chatPage.form.connectorAll,
    draftMessage: "Where is the retry guide?",
    lexicalEnabled: false,
    webSearchEnabled: false,
    webSearchToggleDisabled: false,
    onMessageKeyDown: vi.fn(),
    onSubmit: vi.fn(async (event?: React.FormEvent<HTMLFormElement>) => {
      event?.preventDefault();
    }),
    selectedChatMode: "grounded" as const,
    selectedConnectorTypes: ["jira"] as VisibleConnectorType[],
    selectedModelKey: null,
    selectedSearchLanguages: ["en"] as SearchLanguage[],
    selectableModels: [],
    availableSearchLanguages: ["en", "de"] as SearchLanguage[],
    searchLanguageSummary: englishDictionary.chatPage.form.searchLanguageAll,
    showModelSelector: false,
    showSearchLanguageSelector: true,
    setDraftMessage: vi.fn(),
    setLexicalEnabled: vi.fn(),
    setWebSearchEnabled: vi.fn(),
    setSelectedModelKey: vi.fn(),
    setSelectedChatMode: vi.fn(),
    setSelectedConnectorTypes: vi.fn(),
    setSelectedSearchLanguages: vi.fn(),
    submitPending: false,
    ...overrides,
  };
}

describe("ChatComposer", () => {
  it("disables submit while a submission is pending", () => {
    render(
      <ChatComposer
        dict={englishDictionary}
        locale="en"
        model={buildModel({ submitPending: true })}
      />,
    );

    for (const button of screen.getAllByRole("button", {
      name: englishDictionary.chatPage.form.submitAriaLabel,
    })) {
      expect(button).toBeDisabled();
    }
  });

  it("renders the lexical toggle and updates it when clicked", async () => {
    const user = userEvent.setup();
    const setLexicalEnabled = vi.fn();

    render(
      <ChatComposer
        dict={englishDictionary}
        locale="en"
        model={buildModel({ lexicalEnabled: false, setLexicalEnabled })}
      />,
    );

    const toggle = screen.getAllByRole("switch", {
      name: new RegExp(englishDictionary.chatPage.form.lexicalLabel, "i"),
    }).at(-1)!;

    expect(toggle).toHaveAttribute("aria-checked", "false");

    await user.click(toggle);

    expect(setLexicalEnabled).toHaveBeenCalledWith(true);
  });

  it("renders the web-search toggle with company data enabled and updates it when clicked", async () => {
    const user = userEvent.setup();
    const setWebSearchEnabled = vi.fn();

    render(
      <ChatComposer
        dict={englishDictionary}
        locale="en"
        model={buildModel({
          selectedChatMode: "grounded",
          setWebSearchEnabled,
        })}
      />,
    );

    const toggle = screen.getAllByRole("switch", {
      name: new RegExp(englishDictionary.chatPage.form.webSearchLabel, "i"),
    }).at(-1)!;

    expect(toggle).toHaveAttribute("aria-checked", "false");

    await user.click(toggle);

    expect(setWebSearchEnabled).toHaveBeenCalledWith(true);
  });

  it("renders the web-search toggle in general mode and updates it when clicked", async () => {
    const user = userEvent.setup();
    const setWebSearchEnabled = vi.fn();

    render(
      <ChatComposer
        dict={englishDictionary}
        locale="en"
        model={buildModel({
          selectedChatMode: "general",
          setWebSearchEnabled,
        })}
      />,
    );

    const toggle = screen.getAllByRole("switch", {
      name: new RegExp(englishDictionary.chatPage.form.webSearchLabel, "i"),
    }).at(-1)!;

    expect(toggle).toHaveAttribute("aria-checked", "false");

    await user.click(toggle);

    expect(setWebSearchEnabled).toHaveBeenCalledWith(true);
  });

  it("disables the web-search toggle when the selected model does not support it", async () => {
    const user = userEvent.setup();
    const setWebSearchEnabled = vi.fn();

    render(
      <ChatComposer
        dict={englishDictionary}
        locale="en"
        model={buildModel({
          selectedChatMode: "general",
          webSearchToggleDisabled: true,
          setWebSearchEnabled,
        })}
      />,
    );

    const toggle = screen.getAllByRole("switch", {
      name: new RegExp(englishDictionary.chatPage.form.webSearchLabel, "i"),
    }).at(-1)!;

    expect(toggle).toBeDisabled();

    await user.click(toggle);

    expect(setWebSearchEnabled).not.toHaveBeenCalled();
  });

  it("shows the company-data description in a tooltip and renders the localized toggle in German", async () => {
    const user = userEvent.setup();

    render(
      <ChatComposer
        dict={germanDictionary}
        locale="de"
        model={buildModel()}
      />,
    );

    const companyDataToggle = screen.getAllByRole("switch", {
      name: new RegExp(germanDictionary.chatPage.form.companyDataLabel, "i"),
    }).at(-1)!;

    expect(companyDataToggle).toBeInTheDocument();

    await user.hover(companyDataToggle);

    expect(screen.getByText(germanDictionary.chatPage.form.companyDataHint)).toBeInTheDocument();

    const toggle = screen.getAllByRole("switch", {
      name: new RegExp(germanDictionary.chatPage.form.lexicalLabel, "i"),
    }).at(-1)!;

    expect(toggle).toBeInTheDocument();

    await user.hover(toggle);

    expect(screen.getByText(germanDictionary.chatPage.form.lexicalHint)).toBeInTheDocument();
  });

  it("wires the provided textarea ref to the message input", () => {
    const messageInputRef = createRef<HTMLTextAreaElement>();

    render(
      <ChatComposer
        dict={englishDictionary}
        locale="en"
        model={buildModel({ messageInputRef })}
      />,
    );

    expect(messageInputRef.current).not.toBeNull();
    expect(messageInputRef.current).toHaveAttribute("id", "chat-message");
    messageInputRef.current?.focus();
    expect(messageInputRef.current).toHaveFocus();
  });

  it("renders the message input ready to receive focus on initial mount", () => {
    render(
      <ChatComposer
        dict={englishDictionary}
        locale="en"
        model={buildModel()}
      />,
    );

    expect(screen.getByLabelText(englishDictionary.chatPage.form.messageLabel)).toBeInTheDocument();
  });
});
