import { beforeEach, describe, expect, it } from "vitest";

import { clearLocalStorage } from "@/lib/storage/browser-storage";

import {
  getStoredLexicalPreference,
  persistLexicalPreference,
  resolveLexicalPreference,
} from "@/lib/storage/preferences/lexical";

describe("lexical-preferences", () => {
  beforeEach(() => {
    clearLocalStorage();
  });

  it("defaults both search and chat lexical preferences to off", () => {
    expect(getStoredLexicalPreference("search")).toBe(false);
    expect(getStoredLexicalPreference("chat")).toBe(false);
  });

  it("stores search and chat lexical preferences separately", () => {
    persistLexicalPreference("search", true);

    expect(getStoredLexicalPreference("search")).toBe(true);
    expect(getStoredLexicalPreference("chat")).toBe(false);

    persistLexicalPreference("chat", true);
    persistLexicalPreference("search", false);

    expect(getStoredLexicalPreference("search")).toBe(false);
    expect(getStoredLexicalPreference("chat")).toBe(true);
  });

  it("lets explicit URL overrides win over stored browser preferences", () => {
    persistLexicalPreference("search", true);
    persistLexicalPreference("chat", false);

    expect(resolveLexicalPreference({ surface: "search" })).toBe(true);
    expect(resolveLexicalPreference({ surface: "search", override: "off" })).toBe(false);
    expect(resolveLexicalPreference({ surface: "chat", override: "on" })).toBe(true);
  });
});
