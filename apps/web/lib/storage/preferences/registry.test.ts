import { beforeEach, describe, expect, it } from "vitest";

import { clearLocalStorage, setLocalStorageItem } from "@/lib/storage/browser-storage";

import {
  getStoredSearchLanguagePreference,
  getStoredSearchLanguages,
  persistSearchLanguages,
} from "@/lib/storage/preferences/registry";

describe("search-language preference registry", () => {
  beforeEach(() => {
    clearLocalStorage();
  });

  it("reads the current object storage schema", () => {
    persistSearchLanguages("search", ["de", "en"]);

    expect(getStoredSearchLanguagePreference("search")).toEqual({
      explicit: true,
      languageIds: ["de", "en"],
    });
    expect(getStoredSearchLanguages("search")).toEqual(["de", "en"]);
  });

  it("ignores removed legacy search-language storage keys", () => {
    setLocalStorageItem("data-genie-search-languages", JSON.stringify(["de", "en"]));

    expect(getStoredSearchLanguagePreference("search")).toEqual({
      explicit: false,
      languageIds: [],
    });
  });

  it("falls back safely when the current storage value is malformed", () => {
    setLocalStorageItem("data-genie-search-search-languages", JSON.stringify(["de", "en"]));

    expect(getStoredSearchLanguagePreference("search")).toEqual({
      explicit: false,
      languageIds: [],
    });
  });
});
