import { ArrowUp, SlidersHorizontal, X } from "lucide-react";
import { useEffect, useState } from "react";
import { SEARCH_LANGUAGE_CATALOG } from "@data-genie/shared";

import { AppSelect } from "@/components/app-select";
import { Button } from "@/components/ui/button";
import { ToggleChip } from "@/components/ui/toggle-chip";
import type { Dictionary } from "@/lib/i18n";
import { getSearchLanguageLabel } from "@/lib/search-language-utils";

import {
  allConnectorTypes,
  connectorOptions,
  parseConnectorSelectionFromFormData,
} from "./connector-selection";
import { ToolbarMultiSelect } from "./connector-selection-ui";
import type { useChatPage } from "./use-chat-page";

type ChatComposerModel = ReturnType<typeof useChatPage>["composer"];

export function ChatComposer({
  dict: dictionary,
  model,
  locale,
}: {
  dict: Dictionary;
  model: ChatComposerModel;
  locale: string;
}) {
  const chatPageDict = dictionary.chatPage;
  const [mobileSettingsOpen, setMobileSettingsOpen] = useState(false);
  const {
    composerShellRef,
    messageInputRef,
    connectorSummary,
    draftMessage,
    lexicalEnabled,
    webSearchEnabled,
    webSearchToggleDisabled,
    onMessageKeyDown,
    onSubmit,
    selectedChatMode,
    selectedConnectorTypes,
    selectedModelKey,
    selectedSearchLanguages,
    selectableModels,
    availableSearchLanguages,
    searchLanguageSummary,
    showModelSelector,
    showSearchLanguageSelector,
    setDraftMessage,
    setLexicalEnabled,
    setWebSearchEnabled,
    setSelectedModelKey,
    setSelectedChatMode,
    setSelectedConnectorTypes,
    setSelectedSearchLanguages,
    submitPending,
  } = model;
  const localeKey = locale === "de" ? "de" : "en";

  useEffect(() => {
    if (selectedChatMode !== "grounded") {
      setMobileSettingsOpen(false);
    }
  }, [selectedChatMode]);

  const mobileSettingsSummary =
    selectedChatMode === "grounded"
      ? [
          `${chatPageDict.form.companyDataLabel}: ${chatPageDict.lexicalOn}`,
          connectorSummary,
          searchLanguageSummary,
          `${chatPageDict.form.lexicalLabel}: ${
            lexicalEnabled ? chatPageDict.lexicalOn : chatPageDict.lexicalOff
          }`,
          `${chatPageDict.form.webSearchLabel}: ${
            webSearchEnabled ? chatPageDict.lexicalOn : chatPageDict.lexicalOff
          }`,
        ]
          .filter((value) => value.length > 0)
          .join(" • ")
      : [
          `${chatPageDict.form.companyDataLabel}: ${chatPageDict.lexicalOff}`,
          `${chatPageDict.form.webSearchLabel}: ${
            webSearchEnabled ? chatPageDict.lexicalOn : chatPageDict.lexicalOff
          }`,
        ]
          .filter((value) => value.length > 0)
          .join(" • ");

  const settingsFields = (
    <>
      <input type="hidden" name="chatMode" value={selectedChatMode} />
      <ToggleChip
        checked={selectedChatMode === "grounded"}
        onCheckedChange={(checked) => setSelectedChatMode(checked ? "grounded" : "general")}
        title={chatPageDict.form.companyDataLabel}
        description={chatPageDict.form.companyDataHint}
      />
      {showModelSelector ? (
        <AppSelect
          name="modelKey"
          value={selectedModelKey ?? ""}
          ariaLabel="Model"
          triggerLabel={
            selectableModels.find((entry) => entry.key === selectedModelKey)?.label ?? "Model"
          }
          options={selectableModels.map((entry) => ({
            value: entry.key,
            label: entry.label,
          }))}
          onChange={(value) => setSelectedModelKey(value || null)}
          size="compact"
          className="w-full sm:min-w-40 sm:w-auto"
        />
      ) : null}
      {selectedChatMode === "grounded" ? (
        <>
          <ToolbarMultiSelect
            name="connector"
            values={selectedConnectorTypes}
            summaryLabel={connectorSummary}
            ariaLabel={chatPageDict.form.connectorLabel}
            options={connectorOptions.map((entry) => ({
              value: entry,
              label: dictionary.connectorTypes[entry],
            }))}
            specialOptions={[
              {
                id: "all",
                label: chatPageDict.form.connectorAll,
                active: selectedConnectorTypes.length === connectorOptions.length,
                onSelect: () => setSelectedConnectorTypes(allConnectorTypes),
              },
              {
                id: "none",
                label: chatPageDict.form.connectorNone,
                active: selectedConnectorTypes.length === 0,
                onSelect: () => setSelectedConnectorTypes([]),
              },
            ]}
            onChange={(nextValues) =>
              setSelectedConnectorTypes(parseConnectorSelectionFromFormData(nextValues))
            }
            className="w-full sm:w-auto"
          />
          {showSearchLanguageSelector ? (
            <ToolbarMultiSelect
              name="searchLanguage"
              values={selectedSearchLanguages}
              summaryLabel={searchLanguageSummary}
              ariaLabel={chatPageDict.form.searchLanguageLabel}
              options={SEARCH_LANGUAGE_CATALOG.filter((entry) =>
                availableSearchLanguages.includes(entry.id),
              ).map((entry) => ({
                value: entry.id,
                label: getSearchLanguageLabel(entry.id, localeKey),
              }))}
              specialOptions={[
                {
                  id: "all-search-languages",
                  label: chatPageDict.form.searchLanguageAll,
                  active: selectedSearchLanguages.length === availableSearchLanguages.length,
                  onSelect: () => setSelectedSearchLanguages(availableSearchLanguages),
                },
              ]}
              onChange={(nextValues) =>
                setSelectedSearchLanguages(nextValues as typeof selectedSearchLanguages)
              }
              className="w-full sm:w-auto"
            />
          ) : null}
          <ToggleChip
            name="lexical"
            checked={lexicalEnabled}
            onCheckedChange={setLexicalEnabled}
            title={chatPageDict.form.lexicalLabel}
            description={chatPageDict.form.lexicalHint}
          />
          <ToggleChip
            name="webSearch"
            checked={webSearchEnabled}
            onCheckedChange={setWebSearchEnabled}
            title={chatPageDict.form.webSearchLabel}
            description={
              webSearchToggleDisabled
                ? chatPageDict.form.webSearchUnavailableHint
                : chatPageDict.form.webSearchHint
            }
            disabled={webSearchToggleDisabled}
          />
        </>
      ) : (
        <div className="grid gap-2">
          <ToggleChip
            name="webSearch"
            checked={webSearchEnabled}
            onCheckedChange={setWebSearchEnabled}
            title={chatPageDict.form.webSearchLabel}
            description={
              webSearchToggleDisabled
                ? chatPageDict.form.webSearchUnavailableHint
                : chatPageDict.form.webSearchHint
            }
            disabled={webSearchToggleDisabled}
          />
        </div>
      )}
    </>
  );

  return (
    <div ref={composerShellRef}>
      <form
        className="app-shell-card bg-card/90 relative z-10 w-full transition-[border-color,box-shadow] duration-150 focus-within:border-primary/60 focus-within:ring-2 focus-within:ring-ring/20"
        onSubmit={(event) => void onSubmit(event)}
      >
        <label className="sr-only" htmlFor="chat-message">
          {chatPageDict.form.messageLabel}
        </label>
        <textarea
          ref={messageInputRef}
          id="chat-message"
          name="message"
          value={draftMessage}
          onChange={(event) => setDraftMessage(event.target.value)}
          onKeyDown={onMessageKeyDown}
          placeholder={chatPageDict.form.messagePlaceholder}
          rows={3}
          className="min-h-24 w-full resize-none border-0 bg-transparent px-3 py-3 text-sm leading-6 text-foreground outline-none placeholder:text-muted-foreground/80 sm:min-h-28 sm:px-5 sm:py-5 sm:text-base sm:leading-7"
        />

        <div className="rounded-b-[1.25rem] border-t border-border/60 bg-card/50 px-3 py-3">
          {mobileSettingsOpen ? (
            <>
              <button
                type="button"
                aria-label={chatPageDict.form.closeSettingsAriaLabel}
                className="absolute inset-0 z-10 rounded-[1.25rem] bg-background/10 sm:hidden"
                onClick={() => setMobileSettingsOpen(false)}
              />
              <div className="absolute inset-x-3 bottom-[calc(100%+0.75rem)] z-20 rounded-2xl border border-border/70 bg-card/99 p-3 shadow-[0_20px_50px_-24px_rgba(15,23,42,0.7)] backdrop-blur-2xl sm:hidden">
                <div className="mb-3 flex items-start justify-between gap-3 border-b border-border/60 pb-3">
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-foreground">
                      {chatPageDict.form.settingsTitle}
                    </p>
                    <p className="mt-1 text-xs leading-5 text-muted-foreground">
                      {mobileSettingsSummary}
                    </p>
                  </div>
                  <Button
                    type="button"
                    variant="outline"
                    aria-label={chatPageDict.form.closeSettingsAriaLabel}
                    className="h-9 w-9 shrink-0 rounded-xl p-0"
                    onClick={() => setMobileSettingsOpen(false)}
                  >
                    <X className="h-4 w-4" />
                  </Button>
                </div>
                <div className="grid grid-cols-1 gap-2 text-sm">{settingsFields}</div>
              </div>
            </>
          ) : null}

          <div className="flex flex-col gap-2 sm:gap-3">
            <div className="hidden flex-row gap-2 sm:flex sm:gap-3 xl:flex-row xl:items-center">
              <div className="grid flex-1 grid-cols-1 gap-2 text-sm sm:flex sm:flex-wrap sm:items-center">
                {settingsFields}
              </div>

              <div className="flex justify-end xl:ml-auto">
                <Button
                  type="submit"
                  aria-label={chatPageDict.form.submitAriaLabel}
                  disabled={submitPending || draftMessage.trim().length === 0}
                  className="h-11 w-11 rounded-xl p-0 sm:h-10 sm:w-10"
                >
                  <ArrowUp className="h-4 w-4" />
                </Button>
              </div>
            </div>

            <div className="flex items-center justify-between gap-2 sm:hidden">
              <Button
                type="button"
                variant="outline"
                aria-expanded={mobileSettingsOpen}
                aria-label={chatPageDict.form.settingsAriaLabel}
                className="min-w-0 flex-1 justify-start gap-2 overflow-hidden rounded-xl px-3"
                onClick={() => setMobileSettingsOpen((current) => !current)}
              >
                <SlidersHorizontal className="h-4 w-4 shrink-0" />
                <span className="truncate text-left">
                  {mobileSettingsOpen
                    ? chatPageDict.form.settingsOpenLabel
                    : mobileSettingsSummary}
                </span>
              </Button>

              <Button
                type="submit"
                aria-label={chatPageDict.form.submitAriaLabel}
                disabled={submitPending || draftMessage.trim().length === 0}
                className="h-11 w-11 shrink-0 rounded-xl p-0"
              >
                <ArrowUp className="h-4 w-4" />
              </Button>
            </div>
          </div>
        </div>
      </form>
    </div>
  );
}
