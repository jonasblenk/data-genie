import { describe, expect, it } from "vitest";

import {
  parseChatThreadConnectorSelectionValue,
  parseConnectorSelection,
  parseConnectorSelectionFromFormData,
  serializeChatThreadConnectorSelectionValue,
  serializeConnectorSelection,
} from "@/lib/connector-selection";

describe("connector-selection", () => {
  it("defaults to all managed connectors for empty UI selection values", () => {
    expect(parseConnectorSelection(undefined)).toEqual(["jira", "google_drive"]);
    expect(parseConnectorSelection("")).toEqual(["jira", "google_drive"]);
  });

  it("treats the explicit none marker as no selected connectors", () => {
    expect(parseConnectorSelection("none")).toEqual([]);
    expect(serializeConnectorSelection([])).toBe("none");
  });

  it("filters invalid values and preserves canonical ordering", () => {
    expect(parseConnectorSelection("google_drive,invalid,jira,google_drive")).toEqual([
      "jira",
      "google_drive",
    ]);
  });

  it("serializes all managed UI connectors as undefined", () => {
    expect(serializeConnectorSelection(["jira", "google_drive"])).toBeUndefined();
  });

  it("parses connector form data through the same normalization rules", () => {
    expect(parseConnectorSelectionFromFormData(["google_drive", "jira", "google_drive"])).toEqual([
      "jira",
      "google_drive",
    ]);
  });

  it("preserves legacy sharepoint thread values while defaulting empty threads to managed connectors", () => {
    expect(parseChatThreadConnectorSelectionValue(undefined)).toEqual(["jira", "google_drive"]);
    expect(parseChatThreadConnectorSelectionValue("sharepoint")).toEqual(["sharepoint"]);
    expect(parseChatThreadConnectorSelectionValue("sharepoint,jira")).toEqual(["jira", "sharepoint"]);
  });

  it("keeps chat thread serialization semantics for managed all and legacy connectors", () => {
    expect(serializeChatThreadConnectorSelectionValue(["jira", "google_drive"])).toBeUndefined();
    expect(serializeChatThreadConnectorSelectionValue(["sharepoint"])).toBe("sharepoint");
    expect(serializeChatThreadConnectorSelectionValue(["jira", "sharepoint"])).toBe("jira,sharepoint");
  });
});
