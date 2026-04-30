import { SEARCH_LANGUAGE_CATALOG } from "@data-genie/shared";

import { AppMultiSelect, AppSelect } from "@/components/app-select";
import { FieldLabel } from "@/components/field-label";
import type { SearchLanguage } from "@/lib/api";
import { getSearchLanguageLabel } from "@/lib/search-language-utils";

import { useAdminPageContext } from "../admin-context";
import type { EditableProviderRegistryDraft } from "./admin-ai-settings-utils";
import {
  getDefaultModelOptions,
  getProviderRegistrySelectionOptions,
  getSearchLanguageSummary,
  setDefaultProviderModel,
} from "./admin-ai-settings-utils";

export function AdminProviderRegistryCard({
  draft,
  disabled,
  onDraftChange,
}: {
  draft: EditableProviderRegistryDraft;
  disabled: boolean;
  onDraftChange: (next: EditableProviderRegistryDraft) => void;
}) {
  const { dict, locale } = useAdminPageContext();
  const defaultModelOptions = getDefaultModelOptions(draft);

  return (
    <section className="app-shell-card">
      <div className="border-b border-border/60 px-5 py-4">
        <h3 className="text-sm font-semibold text-foreground">
          {dict.connectorsPage.aiAdmin.providersTitle}
        </h3>
      </div>
      <div className="grid gap-5 p-5">
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block space-y-2">
            <FieldLabel hint={dict.connectorsPage.aiAdmin.userModelSelectionHint}>
              {dict.connectorsPage.aiAdmin.userModelSelection}
            </FieldLabel>
            <AppSelect
              name="userModelSelection"
              ariaLabel={dict.connectorsPage.aiAdmin.userModelSelection}
              value={draft.user_model_selection_enabled ? "enabled" : "disabled"}
              options={getProviderRegistrySelectionOptions(dict)}
              disabled={disabled}
              onChange={(value) =>
                onDraftChange({
                  ...draft,
                  user_model_selection_enabled: value === "enabled",
                })
              }
            />
          </label>

          <label className="block space-y-2">
            <FieldLabel hint={dict.connectorsPage.aiAdmin.defaultModelHint}>
              {dict.connectorsPage.aiAdmin.defaultModel}
            </FieldLabel>
            <AppSelect
              name="defaultModelKey"
              ariaLabel={dict.connectorsPage.aiAdmin.defaultModel}
              value={draft.default_model_key ?? ""}
              options={defaultModelOptions}
              placeholder={dict.connectorsPage.aiAdmin.defaultModelEmpty}
              disabled={disabled}
              onChange={(value) => onDraftChange(setDefaultProviderModel(draft, value || null))}
            />
          </label>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block space-y-2">
            <FieldLabel hint={dict.connectorsPage.llm.searchLanguagesHelper}>
              {dict.connectorsPage.llm.availableSearchLanguages}
            </FieldLabel>
            <AppMultiSelect
              name="availableSearchLanguages"
              values={draft.available_search_languages}
              summaryLabel={getSearchLanguageSummary(
                draft.available_search_languages,
                locale,
                (value, localeKey) => getSearchLanguageLabel(value as SearchLanguage, localeKey),
                dict.connectorsPage.llm.searchLanguagesNone,
              )}
              ariaLabel={dict.connectorsPage.llm.availableSearchLanguages}
              options={SEARCH_LANGUAGE_CATALOG.map((language) => ({
                value: language.id,
                label: getSearchLanguageLabel(language.id, locale === "de" ? "de" : "en"),
              }))}
              onChange={(values) =>
                onDraftChange({
                  ...draft,
                  available_search_languages: values as SearchLanguage[],
                  default_search_languages: draft.default_search_languages.filter((language) =>
                    values.includes(language as SearchLanguage),
                  ),
                })
              }
            />
          </label>

          <label className="block space-y-2">
            <FieldLabel hint={dict.connectorsPage.llm.searchLanguagesDefaultHelper}>
              {dict.connectorsPage.llm.defaultSearchLanguages}
            </FieldLabel>
            <AppMultiSelect
              name="defaultSearchLanguages"
              values={draft.default_search_languages}
              summaryLabel={getSearchLanguageSummary(
                draft.default_search_languages,
                locale,
                (value, localeKey) => getSearchLanguageLabel(value as SearchLanguage, localeKey),
                dict.connectorsPage.llm.searchLanguagesNone,
              )}
              ariaLabel={dict.connectorsPage.llm.defaultSearchLanguages}
              options={SEARCH_LANGUAGE_CATALOG.filter((language) =>
                draft.available_search_languages.includes(language.id as SearchLanguage),
              ).map((language) => ({
                value: language.id,
                label: getSearchLanguageLabel(language.id, locale === "de" ? "de" : "en"),
              }))}
              onChange={(values) =>
                onDraftChange({
                  ...draft,
                  default_search_languages: values as SearchLanguage[],
                })
              }
            />
          </label>
        </div>


      </div>
    </section>
  );
}
