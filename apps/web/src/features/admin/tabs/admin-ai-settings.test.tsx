import { useState, type ReactNode } from "react";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AdminPageProvider } from "../admin-context";
import { AdminEmbeddingsTab } from "./admin-embeddings-tab";
import { AdminProvidersTab } from "./admin-providers-tab";
import { buildEmbeddingFormDraft, buildProviderRegistryDraft } from "./admin-ai-settings-utils";
import { buildEmptyEmbeddingSettings, buildEmptyLlmProviderRegistry } from "../utils/admin-defaults";
import { getDictionary } from "@/lib/i18n";
import type {
  AdminEmbeddingSettingsRecord,
  AdminLlmProviderRegistryRecord,
  ConnectorDashboardData,
} from "@/lib/api";

afterEach(() => {
  cleanup();
});

function renderProvidersTab(
  initialDraft?: AdminLlmProviderRegistryRecord,
  initialApiKeys?: Record<string, string>,
) {
  const dict = getDictionary("en");

  function TestHarness() {
    const [providerRegistryDraft, setProviderRegistryDraft] = useState(
      buildProviderRegistryDraft(initialDraft ?? buildProviderDraft()),
    );

    return (
      <AdminPageProvider
        value={{
          adminAccessRequired: false,
          data: {} as ConnectorDashboardData,
          dict,
          locale: "en",
        }}
      >
        <AdminProvidersTab
          actions={{
            closeDiscoveredProviderModelsDialog: vi.fn(),
            handleDiscoverProviderModels: vi.fn(async () => {}),
            handleImportDiscoveredProviderModels: vi.fn(),
            handleSaveProviderRegistry: vi.fn(async () => {}),
            setProviderRegistryDraft,
          }}
          state={{
            discoveredProviderModelsDialog: null,
            discoveringProviderId: null,
            isSavingProviderRegistry: false,
            providerRegistryDraft,
          }}
        />
      </AdminPageProvider>
    );
  }

  return render(<TestHarness />);
}

function renderEmbeddingsTab(initialDraft?: AdminEmbeddingSettingsRecord) {
  const dict = getDictionary("en");

  function TestHarness() {
    const [embeddingDraft, setEmbeddingDraft] = useState(
      buildEmbeddingFormDraft(initialDraft ?? buildEmptyEmbeddingSettings()),
    );

    return (
      <AdminPageProvider
        value={{
          adminAccessRequired: false,
          data: {} as ConnectorDashboardData,
          dict,
          locale: "en",
        }}
      >
        <AdminEmbeddingsTab
          actions={{
            handleSaveEmbeddingSettings: vi.fn(async () => {}),
            setEmbeddingDraft,
          }}
          state={{
            embeddingDraft,
            isSavingEmbedding: false,
          }}
        />
      </AdminPageProvider>
    );
  }

  return render(<TestHarness />);
}

function buildProviderDraft(): AdminLlmProviderRegistryRecord {
  const draft = buildEmptyLlmProviderRegistry();
  return {
    ...draft,
    user_model_selection_enabled: true,
    default_model_key: "openai:gpt-5-mini",
    providers: draft.providers.map((provider) => {
      if (provider.provider_id !== "openai") {
        return provider;
      }
      return {
        ...provider,
        enabled: true,
        api_key_reference: null,
        has_secret: true,
        masked_secret: "sk-pr***",
        allowed_models: [
          {
            key: "openai:gpt-5-mini",
            model_id: "gpt-5-mini",
            label: "GPT-5 Mini",
            openrouter_provider_slug: null,
            enabled_for_users: true,
            is_default: true,
            origin: "catalog",
          },
        ],
      };
    }),
  };
}

describe("Admin AI settings tabs", () => {
  it("renders the provider tab as an accordion and avoids native selects", async () => {
    const user = userEvent.setup();
    const { container } = renderProvidersTab();

    await user.click(screen.getByRole("button", { name: /OpenAI/i, expanded: false }));
    expect(screen.getByRole("button", { name: /OpenAI/i, expanded: true })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /OpenRouter/i, expanded: false })).toBeInTheDocument();
    expect(screen.getByText("Registry key")).toBeInTheDocument();
    expect(container.querySelectorAll("select")).toHaveLength(0);
  });

  it("can add a custom model and remove it again", async () => {
    const user = userEvent.setup();
    renderProvidersTab();

    await user.click(screen.getByRole("button", { name: /OpenAI/i, expanded: false }));
    expect(screen.getAllByRole("button", { name: "Remove model" })).toHaveLength(1);

    await user.click(screen.getByRole("button", { name: "Add model" }));
    expect(screen.getAllByRole("button", { name: "Remove model" })).toHaveLength(2);

    const removeButtons = screen.getAllByRole("button", { name: "Remove model" });
    await user.click(removeButtons[1]);
    expect(screen.getAllByRole("button", { name: "Remove model" })).toHaveLength(1);
  });

  it("shows an OpenRouter route provider field for OpenRouter model rows", async () => {
    const user = userEvent.setup();
    const draft = buildEmptyLlmProviderRegistry();
    renderProvidersTab({
      ...draft,
      providers: draft.providers.map((provider) =>
        provider.provider_id === "openrouter"
          ? {
              ...provider,
              enabled: true,
              allowed_models: [
                {
                  key: "openrouter:openai/gpt-5-mini",
                  model_id: "openai/gpt-5-mini",
                  label: "OpenAI GPT-5 Mini",
                  openrouter_provider_slug: "openai",
                  enabled_for_users: true,
                  is_default: false,
                  origin: "catalog",
                },
              ],
            }
          : provider,
      ),
    });

    await user.click(screen.getByRole("button", { name: /OpenRouter/i, expanded: false }));
    expect(screen.getByLabelText("Provider")).toHaveValue("openai");
    expect(screen.getByRole("link", { name: "Open model on OpenRouter" })).toHaveAttribute(
      "href",
      "https://openrouter.ai/openai/gpt-5-mini",
    );
  });

  it("switches provider secret source between API key and env var inputs", async () => {
    const user = userEvent.setup();
    renderProvidersTab();

    await user.click(screen.getByRole("button", { name: /OpenAI/i, expanded: false }));
    const apiKeyGroup = screen.getByRole("group", { name: "API key value source" });
    await user.click(within(apiKeyGroup).getByRole("button", { name: "ENV" }));

    expect(screen.getByPlaceholderText("VARIABLE_NAME")).toBeInTheDocument();
  });

  it("renders embeddings with custom selects and disabled-state guidance", async () => {
    const user = userEvent.setup();
    const { container } = renderEmbeddingsTab({
      ...buildEmptyEmbeddingSettings(),
      provider_id: "disabled",
    });

    expect(container.querySelectorAll("select")).toHaveLength(0);
    expect(screen.getByText(/Embeddings are disabled/i)).toBeInTheDocument();

    const providerButton = screen.getByRole("button", { name: "Provider" });
    await user.click(providerButton);
    await user.click(screen.getByRole("option", { name: "OpenRouter" }));

    expect(screen.getByText(/These settings control retrieval embeddings only/i)).toBeInTheDocument();
  });

  it("switches embedding api key mode between stored value and env var input", async () => {
    const user = userEvent.setup();
    renderEmbeddingsTab({
      ...buildEmptyEmbeddingSettings(),
      provider_id: "openai",
    });

    const apiKeyGroup = screen.getByRole("group", { name: "API key value source" });
    await user.click(within(apiKeyGroup).getByRole("button", { name: "ENV" }));

    expect(screen.getByPlaceholderText("VARIABLE_NAME")).toBeInTheDocument();
  });

  it("keeps the embedding model field editable and normalizes whitespace", async () => {
    const user = userEvent.setup();
    renderEmbeddingsTab({
      ...buildEmptyEmbeddingSettings(),
      provider_id: "openai",
    });

    const modelInput = screen.getByLabelText("Model ID");
    await user.type(modelInput, "  text-embedding-3-small  ");

    expect(modelInput).toHaveValue("text-embedding-3-small");
  });

  it("keeps the embedding base url field editable and normalizes whitespace", async () => {
    const user = userEvent.setup();
    renderEmbeddingsTab({
      ...buildEmptyEmbeddingSettings(),
      provider_id: "openai",
    });

    const baseUrlInput = screen.getByLabelText("Base URL");
    await user.type(baseUrlInput, " https://api.openai.com/v1 ");

    expect(baseUrlInput).toHaveValue("https://api.openai.com/v1");
  });
});
