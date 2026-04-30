import { describe, expect, it } from "vitest";

import {
  readOptionalSearchString,
  readSearchLiteral,
  readSearchString,
} from "@/lib/route-search";

describe("route-search helpers", () => {
  it("reads string values and falls back safely", () => {
    expect(readSearchString({ q: "hello" }, "q")).toBe("hello");
    expect(readSearchString({ q: 1 }, "q")).toBe("");
    expect(readOptionalSearchString({ connectors: "jira" }, "connectors")).toBe("jira");
    expect(readOptionalSearchString({ connectors: false }, "connectors")).toBeUndefined();
  });

  it("only accepts the requested literal", () => {
    expect(readSearchLiteral({ lexical: "on" }, "lexical", "on")).toBe("on");
    expect(readSearchLiteral({ lexical: "off" }, "lexical", "on")).toBeUndefined();
  });
});
