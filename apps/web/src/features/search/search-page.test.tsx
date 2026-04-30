import type { ReactNode } from "react";
import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { getDictionary } from "@/lib/i18n";
import {
  clearLocalStorage,
  getLocalStorageItem,
  setLocalStorageItem,
  writeJsonToLocalStorage,
} from "@/lib/storage/browser-storage";
import { createQueryClient } from "@/lib/query-client";

import { SearchPage } from "./search-page";

const navigateMock = vi.fn();
const getSearchPageDataMock = vi.fn();
const queryClients: ReturnType<typeof createQueryClient>[] = [];

vi.mock("@tanstack/react-router", () => ({
  useNavigate: () => navigateMock,
}));

vi.mock("@/lib/api", () => ({
  getApiBaseUrl: () => "http://localhost:8000",
  getSearchPageData: (...args: unknown[]) => getSearchPageDataMock(...args),
}));

vi.mock("@/lib/auth", () => ({
  useAuthCredentialsVersion: () => 1,
}));

vi.mock("@/lib/dev-auth", () => ({
  useDevAuthActorId: () => "alex@example.com",
}));

vi.mock("@/components/app-select", () => ({
  AppMultiSelect: ({
    name,
    values,
    ariaLabel,
  }: {
    name: string;
    values: string[];
    ariaLabel: string;
  }) => (
    <div aria-label={ariaLabel}>
      {values.map((value) => (
        <input key={value} type="hidden" name={name} value={value} readOnly />
      ))}
    </div>
  ),
}));

describe("SearchPage", () => {
  afterEach(() => {
    cleanup();
    while (queryClients.length > 0) {
      queryClients.pop()?.clear();
    }
  });

  beforeEach(() => {
    navigateMock.mockReset();
    getSearchPageDataMock.mockReset();
    clearLocalStorage();
    getSearchPageDataMock.mockResolvedValue({
      apiBaseUrl: "http://localhost:8000",
      apiOnline: true,
      attempted: false,
      query: "",
      connectorTypes: ["jira", "google_drive"],
      noSourcesSelected: false,
      results: [],
    });
  });

  it("defaults lexical search to off and keeps that state on submit", async () => {
    const user = userEvent.setup();
    const englishDictionary = getDictionary("en");

    renderWithQueryClient(
      <SearchPage
        locale="en"
        search={{
          q: "connector retry",
        }}
      />,
    );

    const lexicalToggle = screen.getByRole("switch", {
      name: new RegExp(englishDictionary.searchPage.form.lexicalLabel, "i"),
    });
    expect(lexicalToggle).toHaveAttribute("aria-checked", "false");
    await waitFor(() => expect(getSearchPageDataMock).toHaveBeenCalled());

    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: englishDictionary.searchPage.form.submit }),
      ).toBeEnabled(),
    );
    await user.click(screen.getByRole("button", { name: englishDictionary.searchPage.form.submit }));

    expect(navigateMock).toHaveBeenCalledWith({
      to: "/search",
      search: {
        q: "connector retry",
        connectors: undefined,
        lexical: "off",
      },
    });
    expect(getLocalStorageItem("data-genie-search-lexical-enabled")).toBe("false");
  });

  it("restores the saved search lexical preference from browser storage", async () => {
    setLocalStorageItem("data-genie-search-lexical-enabled", "true");
    const englishDictionary = getDictionary("en");

    renderWithQueryClient(
      <SearchPage
        locale="en"
        search={{
          q: "connector retry",
        }}
      />,
    );

    expect(
      screen.getByRole("switch", {
        name: new RegExp(englishDictionary.searchPage.form.lexicalLabel, "i"),
      }),
    ).toHaveAttribute("aria-checked", "true");

    await waitFor(() =>
      expect(getSearchPageDataMock).toHaveBeenCalledWith(
        expect.objectContaining({ lexicalEnabled: true }),
      ),
    );
  });

  it("restores saved search sources from browser storage", async () => {
    writeJsonToLocalStorage("data-genie-search-connectors", ["jira"]);

    renderWithQueryClient(
      <SearchPage
        locale="en"
        search={{
          q: "connector retry",
        }}
      />,
    );

    await waitFor(() =>
      expect(getSearchPageDataMock).toHaveBeenCalledWith(
        expect.objectContaining({
          connectorTypes: ["jira"],
        }),
      ),
    );
  });

  it("renders the localized lexical search switch in German", async () => {
    const germanDictionary = getDictionary("de");

    renderWithQueryClient(
      <SearchPage
        locale="de"
        search={{
          q: "",
        }}
      />,
    );

    expect(
      screen.getByRole("switch", {
        name: new RegExp(germanDictionary.searchPage.form.lexicalLabel, "i"),
      }),
    ).toBeInTheDocument();
    await waitFor(() => expect(getSearchPageDataMock).toHaveBeenCalled());
  });

  it("focuses the search input on initial page load", () => {
    const englishDictionary = getDictionary("en");

    renderWithQueryClient(
      <SearchPage
        locale="en"
        search={{
          q: "",
        }}
      />,
    );

    expect(
      screen.getByRole("searchbox", {
        name: englishDictionary.searchPage.form.queryLabel,
      }),
    ).toHaveFocus();
  });

  it("shows the drive path in search results", async () => {
    getSearchPageDataMock.mockResolvedValue({
      apiBaseUrl: "http://localhost:8000",
      apiOnline: true,
      attempted: true,
      query: "salary slips",
      connectorTypes: ["google_drive"],
      noSourcesSelected: false,
      results: [
        {
          score: 88,
          snippet: "Path: shared / jonas_blenk / salary_slips",
          citation: {
            document_id: "doc-1",
            chunk_id: "chunk-1",
            connector_type: "google_drive",
            title: "202501",
            source_url: "https://drive.google.com/file/d/doc-1/view",
            citation_text: "202501 · chunk 1",
            path: "shared / jonas_blenk / salary_slips",
          },
        },
      ],
    });

    renderWithQueryClient(
      <SearchPage
        locale="en"
        search={{
          q: "salary slips",
        }}
      />,
    );

    const resultCard = await screen.findByRole("link", { name: /202501/i });
    expect(within(resultCard).getByText("shared / jonas_blenk / salary_slips")).toBeInTheDocument();
  });
});

function renderWithQueryClient(ui: ReactNode) {
  const queryClient = createQueryClient();
  queryClients.push(queryClient);

  return render(<QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>);
}
