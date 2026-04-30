import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { ApprovalRecord } from "@/lib/api";
import { getDictionary } from "@/lib/i18n";

import { buildPendingActionPreviews } from "./approvals/approval-helpers";
import { ChatConversation } from "./chat-conversation";
import { AssistantMeta } from "./message-rendering";

const englishDictionary = getDictionary("en");
const germanDictionary = getDictionary("de");

function buildConversationModel(toolCount: number) {
  return {
    approvalError: null,
    apiOnline: true,
    attempted: true,
    getApprovalPending: vi.fn(() => false),
    getApprovalRecord: vi.fn(() => null),
    noSourcesSelected: false,
    onConnectApprovalPlugin: vi.fn(async () => {}),
    onApprovalDecision: vi.fn(async () => {}),
    onCreateApproval: vi.fn(async () => {}),
    pendingActionPreviews: [],
    preferredApprovalConnector: null,
    preferredApprovalConnectorName: undefined,
    renderedMessages: [
      {
        id: "assistant-1",
        role: "assistant" as const,
        content: toolCount > 1 ? "Still working through the sources." : "",
        citations: [],
        toolCalls: Array.from({ length: toolCount }, (_value, index) => ({
          id: `tool-${index + 1}`,
          phase: index === 0 ? "seed_search" : "live_read",
          toolName: index === 0 ? "google_drive_search_documents" : "google_drive_read_document",
          connectorType: "google_drive",
          llmInitiated: true,
          arguments: { query: "salary slips" },
          resultSummary: index === 0 ? "Found 5 authorized results." : `Read slip ${index}.`,
          title: index === 0 ? "Salary slips" : `Salary Slip ${index}`,
          status: "completed",
          startedAt: "2026-03-20T10:00:00Z",
          completedAt: "2026-03-20T10:00:01Z",
        })),
        generationProvider: null,
        generationModel: null,
        generationUsage: null,
        responseDurationSeconds: null,
        createdAt: "2026-03-20T10:00:00Z",
        transient: true,
        waiting: true,
      },
    ],
  };
}

describe("ChatConversation", () => {
  it("does not build approval previews for Jira search tool calls", () => {
    const previews = buildPendingActionPreviews(
      [
        {
          id: "assistant-search-only",
          role: "assistant",
          content: "No hits found.",
          citations: [],
          toolCalls: [
            {
              id: "tool-search-1",
              phase: "seed_search",
              toolName: "jira_search_issues",
              connectorType: "jira",
              pluginId: "jira",
              pluginLabel: "Jira",
              toolKind: "search",
              llmInitiated: true,
              arguments: { query: "JHP-606" },
              resultSummary: "Found 0 authorized Jira search results.",
              status: "completed",
            },
          ],
          generationProvider: null,
          generationModel: null,
          generationUsage: null,
          responseDurationSeconds: null,
          createdAt: "2026-04-15T17:06:34Z",
        },
      ],
      englishDictionary.chatPage,
    );

    expect(previews).toEqual([]);
  });

  it("builds approval previews from the generic tool display payload", () => {
    const previews = buildPendingActionPreviews(
      [
        {
          id: "assistant-preview-envelope",
          role: "assistant",
          content: "I drafted the update.",
          citations: [],
          toolCalls: [
            {
              id: "tool-write-1",
              phase: "approval_request",
              toolName: "jira_update_issue",
              connectorType: "jira",
              pluginId: "jira",
              pluginLabel: "Jira",
              toolKind: "write",
              llmInitiated: true,
              arguments: {},
              result: {
                display_payload: {
                  approval_preview: {
                    target_value: "PLAT-17",
                    target_url: "https://jira.example.com/browse/PLAT-17",
                    request_payload: {
                      issue_key: "PLAT-17",
                      operations: [{ type: "comment", comment_body: "Starting this next." }],
                    },
                    operations: [
                      {
                        id: "comment:0",
                        type: "comment",
                        value: "Starting this next.",
                        editable: true,
                        payload: { type: "comment", comment_body: "Starting this next." },
                      },
                    ],
                  },
                },
              },
              status: "completed",
            },
          ],
          generationProvider: null,
          generationModel: null,
          generationUsage: null,
          responseDurationSeconds: null,
          createdAt: "2026-04-15T17:06:34Z",
        },
      ],
      englishDictionary.chatPage,
    );

    expect(previews).toEqual([
      expect.objectContaining({
        key: "tool-write-1",
        toolName: "jira_update_issue",
        pluginId: "jira",
        pluginLabel: "Jira",
        targetValue: "PLAT-17",
        targetUrl: "https://jira.example.com/browse/PLAT-17",
        summaryLabel: englishDictionary.chatPage.approvalPreview.updatePreviewLabel,
        actionValue: englishDictionary.chatPage.approvalPreview.commentActionValue,
        requestPayload: {
          issue_key: "PLAT-17",
          operations: [{ type: "comment", comment_body: "Starting this next." }],
        },
        operations: [
          expect.objectContaining({
            id: "comment:0",
            type: "comment",
            value: "Starting this next.",
            editable: true,
          }),
        ],
      }),
    ]);
  });

  it("updates the in-flight tool call chip while an assistant message is still waiting", () => {
    const { rerender } = render(
      <ChatConversation dictionary={englishDictionary} model={buildConversationModel(1)} />,
    );

    expect(screen.getByRole("button", { name: /tool calls:\s*1/i })).toBeInTheDocument();
    expect(screen.getByText(englishDictionary.chatPage.waitingForAnswer)).toBeInTheDocument();

    rerender(<ChatConversation dictionary={englishDictionary} model={buildConversationModel(2)} />);

    expect(screen.getByRole("button", { name: /tool calls:\s*2/i })).toBeInTheDocument();
  });

  it("updates the approval chip when the Jira approval is rejected", () => {
    const getApprovalRecord = vi.fn((): ApprovalRecord => ({
      id: "approval-1",
      session_id: "thread-1",
      requested_by_user_id: "user-1",
      status: "rejected",
      tool_name: "jira_update_issue",
      request_payload_json: {
        issue_key: "JHP-317",
        operations: [{ type: "comment", comment_body: "I will take this task next" }],
      },
      result_payload_json: {},
      approved_by_user_id: null,
      approved_at: null,
      executed_at: null,
      error_message: "Rejected from inline chat approval.",
      created_at: "2026-03-20T10:00:00Z",
    }));

    render(
      <ChatConversation
        dictionary={englishDictionary}
        model={{
          ...buildConversationModel(0),
          getApprovalRecord,
          pendingActionPreviews: [{
            key: "approval-1",
            messageId: "assistant-1",
            issueKey: "JHP-317",
            approvalId: "approval-1",
            toolName: "jira_update_issue",
            transitionName: null,
            commentBody: "I will take this task next",
            operations: [{ type: "comment", commentBody: "I will take this task next" }],
            actionValue: englishDictionary.chatPage.approvalPreview.commentActionValue,
            targetValue: "JHP-317",
            targetUrl: null,
            summaryLabel: englishDictionary.chatPage.approvalPreview.updatePreviewLabel,
            summaryValue: "Comment to post: I will take this task next",
          }],
          preferredApprovalConnector: {
            id: "connector-1",
            plugin_id: "jira",
            plugin_label: "Jira",
            name: "Jira",
            status: "active",
            has_credentials: true,
            workspace_connector_ready: true,
            user_auth_ready: true,
            user_auth_status: "connected",
            user_auth_display_name: "Alex Example",
            user_auth_last_verified_at: null,
          },
          preferredApprovalConnectorName: "Jira",
        }}
      />,
    );

    expect(screen.getByText("Approval rejected")).toBeInTheDocument();
    expect(screen.queryByText("Approval status")).not.toBeInTheDocument();
    expect(screen.queryByText("Approval rejected: Rejected from inline chat approval.")).not.toBeInTheDocument();
  });

  it("renders the target chip as a link when a Jira URL is available and omits the result text", () => {
    const getApprovalRecord = vi.fn((): ApprovalRecord => ({
      id: "approval-1",
      session_id: "thread-1",
      requested_by_user_id: "user-1",
      status: "executed",
      tool_name: "jira_update_issue",
      request_payload_json: {
        issue_key: "JHP-317",
        operations: [{ type: "comment", comment_body: "I will take this task next" }],
      },
      result_payload_json: {
        issue_url: "https://example.atlassian.net/browse/JHP-317",
      },
      approved_by_user_id: "user-1",
      approved_at: "2026-03-20T10:00:00Z",
      executed_at: "2026-03-20T10:00:05Z",
      error_message: null,
      created_at: "2026-03-20T10:00:00Z",
    }));

    render(
      <ChatConversation
        dictionary={englishDictionary}
        model={{
          ...buildConversationModel(0),
          getApprovalRecord,
          pendingActionPreviews: [{
            key: "approval-1",
            messageId: "assistant-1",
            issueKey: "JHP-317",
            approvalId: "approval-1",
            toolName: "jira_update_issue",
            transitionName: null,
            commentBody: "I will take this task next",
            operations: [{ type: "comment", commentBody: "I will take this task next" }],
            actionValue: englishDictionary.chatPage.approvalPreview.commentActionValue,
            targetValue: "JHP-317",
            targetUrl: null,
            summaryLabel: englishDictionary.chatPage.approvalPreview.updatePreviewLabel,
            summaryValue: "Comment to post: I will take this task next",
          }],
          preferredApprovalConnector: {
            id: "connector-1",
            plugin_id: "jira",
            plugin_label: "Jira",
            name: "Jira",
            status: "active",
            has_credentials: true,
            workspace_connector_ready: true,
            user_auth_ready: true,
            user_auth_status: "connected",
            user_auth_display_name: "Alex Example",
            user_auth_last_verified_at: null,
          },
          preferredApprovalConnectorName: "Jira",
        }}
      />,
    );

    const targetLink = screen.getByRole("link", { name: "JHP-317" });
    expect(targetLink).toHaveAttribute("href", "https://example.atlassian.net/browse/JHP-317");
    expect(screen.queryByText("Connector action executed. Result: https://example.atlassian.net/browse/JHP-317")).not.toBeInTheDocument();
  });

  it("renders the target chip as a link for pending Jira approvals when a preview URL is available", () => {
    const view = render(
      <ChatConversation
        dictionary={englishDictionary}
        model={{
          ...buildConversationModel(0),
          pendingActionPreviews: [{
            key: "approval-1",
            messageId: "assistant-1",
            issueKey: "JHP-317",
            approvalId: "approval-1",
            toolName: "jira_update_issue",
            transitionName: null,
            commentBody: "I will take this task next",
            operations: [{ type: "comment", commentBody: "I will take this task next" }],
            actionValue: englishDictionary.chatPage.approvalPreview.commentActionValue,
            targetValue: "JHP-317",
            targetUrl: "https://example.atlassian.net/browse/JHP-317",
            summaryLabel: englishDictionary.chatPage.approvalPreview.updatePreviewLabel,
            summaryValue: "Comment to post: I will take this task next",
          }],
          preferredApprovalConnector: {
            id: "connector-1",
            plugin_id: "jira",
            plugin_label: "Jira",
            name: "Jira",
            status: "active",
            has_credentials: true,
            workspace_connector_ready: true,
            user_auth_ready: true,
            user_auth_status: "connected",
            user_auth_display_name: "Alex Example",
            user_auth_last_verified_at: null,
          },
          preferredApprovalConnectorName: "Jira",
          getApprovalRecord: vi.fn((): ApprovalRecord => ({
            id: "approval-1",
            session_id: "thread-1",
            requested_by_user_id: "user-1",
            status: "pending",
            tool_name: "jira_update_issue",
            request_payload_json: {
              issue_key: "JHP-317",
              operations: [{ type: "comment", comment_body: "I will take this task next" }],
            },
            result_payload_json: {},
            approved_by_user_id: null,
            approved_at: null,
            executed_at: null,
            error_message: null,
            created_at: "2026-03-20T10:00:00Z",
          })),
        }}
      />,
    );

    expect(within(view.container).getByRole("link", { name: "JHP-317" })).toHaveAttribute(
      "href",
      "https://example.atlassian.net/browse/JHP-317",
    );
  });

  it("keeps multiple approval previews attached to their source assistant messages", () => {
    const view = render(
      <ChatConversation
        dictionary={englishDictionary}
        model={{
          ...buildConversationModel(0),
          getApprovalRecord: vi.fn((previewKey: string): ApprovalRecord | null =>
            previewKey === "approval-2"
              ? {
                  id: "approval-2",
                  session_id: "thread-1",
                  requested_by_user_id: "user-1",
                  status: "pending",
                  tool_name: "jira_update_issue",
                  request_payload_json: {
                    issue_key: "JHP-318",
                    operations: [{ type: "transition", transition_name: "Done" }],
                  },
                  result_payload_json: {},
                  approved_by_user_id: null,
                  approved_at: null,
                  executed_at: null,
                  error_message: null,
                  created_at: "2026-03-20T10:02:00Z",
                }
              : null,
          ),
          pendingActionPreviews: [
            {
              key: "approval-1",
              messageId: "assistant-1",
              issueKey: "JHP-317",
              approvalId: null,
              toolName: "jira_update_issue",
              transitionName: null,
              commentBody: "First update",
              operations: [{ type: "comment", commentBody: "First update" }],
              actionValue: englishDictionary.chatPage.approvalPreview.commentActionValue,
              targetValue: "JHP-317",
              targetUrl: null,
              summaryLabel: englishDictionary.chatPage.approvalPreview.updatePreviewLabel,
              summaryValue: "Comment to post: First update",
            },
            {
              key: "approval-2",
              messageId: "assistant-2",
              issueKey: "JHP-318",
              approvalId: "approval-2",
              toolName: "jira_update_issue",
              transitionName: "Done",
              commentBody: null,
              operations: [{ type: "transition", transitionName: "Done" }],
              actionValue: englishDictionary.chatPage.approvalPreview.transitionActionValue,
              targetValue: "JHP-318",
              targetUrl: null,
              summaryLabel: englishDictionary.chatPage.approvalPreview.updatePreviewLabel,
              summaryValue: "Transition target: Done",
            },
          ],
          preferredApprovalConnector: {
            id: "connector-1",
            plugin_id: "jira",
            plugin_label: "Jira",
            name: "Jira",
            status: "active",
            has_credentials: true,
            workspace_connector_ready: true,
            user_auth_ready: true,
            user_auth_status: "connected",
            user_auth_display_name: "Alex Example",
            user_auth_last_verified_at: null,
          },
          preferredApprovalConnectorName: "Jira",
          renderedMessages: [
            {
              ...buildConversationModel(0).renderedMessages[0],
              id: "assistant-1",
              waiting: false,
              content: "First Jira change",
              toolCalls: [],
            },
            {
              id: "user-2",
              role: "user" as const,
              content: "And one more",
              citations: [],
              toolCalls: [],
              generationProvider: null,
              generationModel: null,
              generationUsage: null,
              responseDurationSeconds: null,
              createdAt: "2026-03-20T10:01:00Z",
            },
            {
              ...buildConversationModel(0).renderedMessages[0],
              id: "assistant-2",
              waiting: false,
              content: "Second Jira change",
              toolCalls: [],
              createdAt: "2026-03-20T10:02:00Z",
            },
          ],
        }}
      />,
    );

    const firstMessage = screen.getByText("First Jira change");
    const firstPreview = screen.getByText("First update");
    const secondMessage = screen.getByText("Second Jira change");
    const secondPreview = screen.getByText("Done");
    const interstitialUserMessage = screen.getByText("And one more");

    expect(
      firstMessage.compareDocumentPosition(firstPreview) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      firstPreview.compareDocumentPosition(interstitialUserMessage) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      secondMessage.compareDocumentPosition(secondPreview) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(within(view.container).getAllByText("Awaiting approval")).toHaveLength(1);
  });

  it("renders a separate card for each Jira update action", () => {
    const view = render(
      <ChatConversation
        dictionary={englishDictionary}
        model={{
          ...buildConversationModel(0),
          pendingActionPreviews: [{
            key: "approval-1",
            messageId: "assistant-1",
            issueKey: "JHP-317",
            approvalId: "approval-1",
            toolName: "jira_update_issue",
            transitionName: "Blocked",
            commentBody: "I will take this task next",
            operations: [
              { type: "comment", commentBody: "I will take this task next" },
              { type: "transition", transitionName: "Blocked" },
            ],
            actionValue: englishDictionary.chatPage.approvalPreview.multiActionValue,
            targetValue: "JHP-317",
            targetUrl: null,
            summaryLabel: englishDictionary.chatPage.approvalPreview.updatePreviewLabel,
            summaryValue: "Comment to post: I will take this task next\nTransition target: Blocked",
          }],
          preferredApprovalConnector: {
            id: "connector-1",
            plugin_id: "jira",
            plugin_label: "Jira",
            name: "Jira",
            status: "active",
            has_credentials: true,
            workspace_connector_ready: true,
            user_auth_ready: true,
            user_auth_status: "connected",
            user_auth_display_name: "Alex Example",
            user_auth_last_verified_at: null,
          },
          preferredApprovalConnectorName: "Jira",
        }}
      />,
    );

    expect(within(view.container).getByText("Planned updates")).toBeInTheDocument();
    expect(within(view.container).getByText("Comment to post")).toBeInTheDocument();
    expect(within(view.container).getByText("I will take this task next")).toBeInTheDocument();
    expect(within(view.container).getByText("Transition target")).toBeInTheDocument();
    expect(within(view.container).getByText("Blocked")).toBeInTheDocument();
    expect(within(view.container).queryByText("Comment to post: I will take this task next")).not.toBeInTheDocument();
  });
});

describe("AssistantMeta", () => {
  it("shows search results and uses the search query as the tool-call title", async () => {
    const user = userEvent.setup();

    const view = render(
      <AssistantMeta
        messageId="assistant-4"
        citations={[]}
        toolCalls={[
          {
            id: "tool-search-1",
            phase: "seed_search",
            toolName: "jira.search_issues",
            connectorType: "jira",
            llmInitiated: true,
            arguments: { query: "salary slips" },
            resultSummary: "Found 5 authorized Jira search results.",
            searchResults: [
              { title: "PAY-101 January Salary Slip" },
              { title: "PAY-102 February Salary Slip" },
              { title: "PAY-103 March Salary Slip" },
              { title: "PAY-104 April Salary Slip" },
              { title: "PAY-105 May Salary Slip" },
            ],
            status: "completed",
          },
        ]}
        data={undefined}
        dictionary={englishDictionary}
      />,
    );

    await user.click(within(view.container).getByRole("button", { name: /tool calls:\s*1/i }));

    expect(within(view.container).getAllByText("salary slips").length).toBeGreaterThan(0);
    expect(within(view.container).getByText("PAY-101 January Salary Slip")).toBeInTheDocument();
    expect(within(view.container).getByText("PAY-105 May Salary Slip")).toBeInTheDocument();
    expect(within(view.container).getByText(englishDictionary.chatPage.toolCallMeta.query)).toBeInTheDocument();
    expect(within(view.container).getByText("Found 5 authorized Jira search results.")).toBeInTheDocument();
    expect(within(view.container).queryByText(englishDictionary.chatPage.toolCallMeta.toolChip)).not.toBeInTheDocument();
  });

  it("shows non-llm tool calls and labels who initiated them", async () => {
    const user = userEvent.setup();

    const view = render(
      <AssistantMeta
        messageId="assistant-tools-all"
        citations={[]}
        toolCalls={[
          {
            id: "tool-system-1",
            phase: "seed_search",
            toolName: "jira.search_issues",
            connectorType: "jira",
            llmInitiated: false,
            arguments: { query: "jobelhome platform" },
            resultSummary: "Found 3 authorized Jira search results.",
            status: "completed",
          },
          {
            id: "tool-llm-1",
            phase: "live_read",
            toolName: "jira.read_issue",
            connectorType: "jira",
            llmInitiated: true,
            arguments: { issue_key: "PLAT-17" },
            resultSummary: "Read live source content for PLAT-17.",
            title: "PLAT-17",
            status: "completed",
          },
        ]}
        data={undefined}
        dictionary={englishDictionary}
      />,
    );

    await user.click(within(view.container).getByRole("button", { name: /tool calls:\s*2/i }));

    expect(within(view.container).getByText("Found 3 authorized Jira search results.")).toBeInTheDocument();
    expect(within(view.container).getAllByText(englishDictionary.chatPage.toolCallMeta.initiatedBy)).toHaveLength(2);
    expect(within(view.container).getByText(englishDictionary.chatPage.toolCallMeta.initiatedBySystem)).toBeInTheDocument();
    expect(within(view.container).getByText(englishDictionary.chatPage.toolCallMeta.initiatedByLlm)).toBeInTheDocument();
  });

  it("shows a specific title for Jira approval requests instead of the generic fallback", async () => {
    const user = userEvent.setup();

    const view = render(
      <AssistantMeta
        messageId="assistant-tools-approval"
        citations={[]}
        toolCalls={[
          {
            id: "tool-approval-1",
            phase: "approval_request",
            toolName: "jira_update_issue",
            connectorType: "jira",
            toolKind: "write",
            llmInitiated: true,
            arguments: {
              issue_key: "JHP-317",
              operations: [{ type: "comment", comment_body: "I will take this task next." }],
            },
            resultSummary: "Created pending approval for Jira update on JHP-317.",
            status: "completed",
          },
        ]}
        data={undefined}
        dictionary={englishDictionary}
      />,
    );

    await user.click(within(view.container).getByRole("button", { name: /tool calls:\s*1/i }));

    expect(within(view.container).getByText("Add comment · JHP-317")).toBeInTheDocument();
    expect(within(view.container).queryByText(englishDictionary.chatPage.toolCallFallbackTitle)).not.toBeInTheDocument();
  });

  it("deduplicates sources when citations and tool calls point to the same document", async () => {
    const user = userEvent.setup();

    const view = render(
      <AssistantMeta
        messageId="assistant-3"
        citations={[
          {
            document_id: "doc-1",
            chunk_id: "chunk-1",
            connector_type: "google_drive",
            title: "Q1 Plan",
            source_url: "https://drive.google.com/file/d/doc-1/view",
            citation_text: null,
            snippet: "Q1 plan details",
            score: 0.91,
          },
        ]}
        toolCalls={[
          {
            id: "tool-1",
            phase: "live_read",
            toolName: "google_drive.read_document",
            connectorType: "google_drive",
            arguments: {},
            resultSummary: "Read the latest plan.",
            documentId: "doc-1",
            title: "Q1 Plan",
            sourceUrl: "https://drive.google.com/file/d/doc-1/view",
            status: "completed",
          },
        ]}
        data={undefined}
        dictionary={englishDictionary}
      />,
    );

    expect(within(view.container).getByRole("button", { name: /sources:\s*1/i })).toBeInTheDocument();

    await user.click(within(view.container).getByRole("button", { name: /sources:\s*1/i }));

    expect(within(view.container).getAllByText("Q1 Plan")).toHaveLength(1);
  });

  it("shows citation-only sources even when no live-read tool call exists", async () => {
    const user = userEvent.setup();

    const view = render(
      <AssistantMeta
        messageId="assistant-4"
        citations={[
          {
            document_id: "doc-citation-only",
            chunk_id: "chunk-citation-only",
            connector_type: "jira",
            title: "Citation-only source",
            source_url: "https://jira.example.com/browse/CIT-1",
            citation_text: null,
            snippet: "Returned directly from citations",
            score: 0.84,
          },
        ]}
        toolCalls={[]}
        data={undefined}
        dictionary={englishDictionary}
      />,
    );

    expect(within(view.container).getByRole("button", { name: /sources:\s*1/i })).toBeInTheDocument();

    await user.click(within(view.container).getByRole("button", { name: /sources:\s*1/i }));

    expect(within(view.container).getByText("Citation-only source")).toBeInTheDocument();
    expect(within(view.container).getByRole("link", { name: /citation-only source/i })).toHaveAttribute(
      "href",
      "https://jira.example.com/browse/CIT-1",
    );
  });

  it("shows drive path on cited sources", async () => {
    const user = userEvent.setup();

    const view = render(
      <AssistantMeta
        messageId="assistant-path"
        citations={[
          {
            document_id: "doc-drive-path",
            chunk_id: "chunk-drive-path",
            connector_type: "google_drive",
            title: "202501",
            source_url: "https://drive.google.com/file/d/doc-drive-path/view",
            citation_text: null,
            path: "shared / jonas_blenk / salary_slips",
            snippet: "Path: shared / jonas_blenk / salary_slips",
            score: 0.95,
          },
        ]}
        toolCalls={[]}
        data={undefined}
        dictionary={englishDictionary}
      />,
    );

    await user.click(within(view.container).getByRole("button", { name: /sources:\s*1/i }));

    expect(within(view.container).getAllByText("shared / jonas_blenk / salary_slips").length).toBeGreaterThan(0);
  });

  it("keeps search tool calls out of sources while preserving cited sources", async () => {
    const user = userEvent.setup();

    const view = render(
      <AssistantMeta
        messageId="assistant-5"
        citations={[
          {
            document_id: "doc-search-only",
            chunk_id: "chunk-1",
            connector_type: "jira",
            title: "Search-only citation",
            source_url: "https://jira.example.com/browse/SEARCH-1",
            citation_text: null,
            snippet: "Not opened",
            score: 0.82,
          },
          {
            document_id: "doc-opened",
            chunk_id: "chunk-2",
            connector_type: "google_drive",
            title: "Opened source",
            source_url: "https://drive.google.com/file/d/doc-opened/view",
            citation_text: null,
            snippet: "Opened and cited",
            score: 0.91,
          },
        ]}
        toolCalls={[
          {
            id: "tool-search",
            phase: "seed_search",
            toolName: "jira.search_issues",
            connectorType: "jira",
            arguments: { query: "search-only citation" },
            resultSummary: "Found 1 authorized Jira search result.",
            searchResults: [{ title: "Search-only citation" }],
            status: "completed",
          },
          {
            id: "tool-read",
            phase: "live_read",
            toolName: "google_drive.read_document",
            connectorType: "google_drive",
            arguments: {},
            resultSummary: "Read the opened source.",
            documentId: "doc-opened",
            title: "Opened source",
            sourceUrl: "https://drive.google.com/file/d/doc-opened/view",
            status: "completed",
          },
        ]}
        data={undefined}
        dictionary={englishDictionary}
      />,
    );

    expect(within(view.container).getByRole("button", { name: /sources:\s*2/i })).toBeInTheDocument();

    await user.click(within(view.container).getByRole("button", { name: /sources:\s*2/i }));

    expect(within(view.container).getByText("Opened source")).toBeInTheDocument();
    expect(within(view.container).getByText("Search-only citation")).toBeInTheDocument();
    expect(within(view.container).queryByText(englishDictionary.chatPage.toolCallMeta.toolChip)).not.toBeInTheDocument();
  });

  it("keeps cited sources in citation order and appends inspected-only sources after them", async () => {
    const user = userEvent.setup();

    const view = render(
      <AssistantMeta
        messageId="assistant-order"
        citations={[
          {
            document_id: "doc-citation-1",
            chunk_id: "chunk-1",
            connector_type: "jira",
            title: "First cited source",
            source_url: "https://jira.example.com/browse/CIT-1",
            citation_text: null,
            snippet: "First snippet",
            score: 0.81,
          },
          {
            document_id: "doc-citation-2",
            chunk_id: "chunk-2",
            connector_type: "google_drive",
            title: "Second cited source",
            source_url: "https://drive.google.com/file/d/CIT-2/view",
            citation_text: null,
            snippet: "Second snippet",
            score: 0.92,
          },
        ]}
        toolCalls={[
          {
            id: "tool-extra-read",
            phase: "live_read",
            toolName: "google_drive.read_document",
            connectorType: "google_drive",
            llmInitiated: true,
            arguments: {},
            resultSummary: "Inspected an extra folder.",
            documentId: "doc-extra",
            title: "Inspected-only source",
            sourceUrl: "https://drive.google.com/drive/folders/extra",
            status: "completed",
          },
          {
            id: "tool-cited-read",
            phase: "live_read",
            toolName: "jira.read_issue",
            connectorType: "jira",
            llmInitiated: true,
            arguments: {},
            resultSummary: "Opened the first cited source.",
            documentId: "doc-citation-1",
            title: "First cited source",
            sourceUrl: "https://jira.example.com/browse/CIT-1",
            status: "completed",
          },
        ]}
        data={undefined}
        dictionary={englishDictionary}
      />,
    );

    await user.click(within(view.container).getByRole("button", { name: /sources:\s*3/i }));

    const sourceLinks = within(view.container).getAllByRole("link");
    expect(sourceLinks[0]).toHaveTextContent("First cited source");
    expect(sourceLinks[1]).toHaveTextContent("Second cited source");
    expect(sourceLinks[2]).toHaveTextContent("Inspected-only source");
    expect(within(view.container).queryByText("[1]")).not.toBeInTheDocument();
    expect(within(view.container).queryByText("[2]")).not.toBeInTheDocument();
  });
});
