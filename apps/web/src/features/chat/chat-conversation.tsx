import { MessageSquareText, Radar, ShieldCheck } from "lucide-react";

import type { Dictionary } from "@/lib/i18n";

import { resolveApprovalTargetUrl } from "./approvals/approval-helpers";
import { InlineApprovalPreview, type ApprovalUpdateCard } from "./approvals/inline-approval-preview";
import { ConversationState } from "./conversation/conversation-state";
import {
  AssistantMeta,
  MessageBubble,
} from "./message-rendering";
import type { useChatPage } from "./use-chat-page";

type ChatConversationModel = ReturnType<typeof useChatPage>["conversation"];

function buildApprovalConnectLabel({
  reconnect,
  pluginLabel,
  fallback,
}: {
  reconnect: boolean;
  pluginLabel: string | null;
  fallback: string;
}) {
  if (!pluginLabel) {
    return fallback;
  }
  return reconnect ? `Reconnect ${pluginLabel}` : `Connect ${pluginLabel}`;
}

function buildApprovalCardTitle(pluginLabel: string | null, fallback: string) {
  if (!pluginLabel) {
    return fallback;
  }
  return `Review ${pluginLabel} update`;
}

function buildApprovalUpdateCards(
  preview: ChatConversationModel["pendingActionPreviews"][number],
  chatCopy: Dictionary["chatPage"],
): ApprovalUpdateCard[] {
  if (preview.operations?.length) {
      return preview.operations.map((operation) => ({
        id: ("id" in operation && typeof operation.id === "string" ? operation.id : undefined) ?? `${operation.type}`,
        editable: ("editable" in operation && typeof operation.editable === "boolean" ? operation.editable : undefined) ?? operation.type === "comment",
        label:
          ("label" in operation && typeof operation.label === "string" ? operation.label : undefined) ??
        (operation.type === "comment"
          ? chatCopy.approvalPreview.commentPreviewLabel
          : operation.type === "transition"
            ? chatCopy.approvalPreview.transitionPreviewLabel
            : operation.type === "assign"
              ? chatCopy.approvalPreview.assignPreviewLabel
              : chatCopy.approvalPreview.editFieldsPreviewLabel),
      value:
        ("value" in operation && typeof operation.value === "string" ? operation.value : undefined) ??
        (operation.type === "comment"
          ? operation.commentBody ?? ""
          : operation.type === "transition"
            ? operation.transitionName ?? ""
            : operation.type === "assign"
              ? operation.accountId ?? chatCopy.approvalPreview.unassignedValue
              : Object.keys(operation.fields ?? {}).join(", ")),
    }));
  }

  return [{
    id: "summary",
    label: preview.summaryLabel,
    value: preview.summaryValue,
  }];
}

export function ChatConversation({
  dictionary,
  model,
  composerHeight = 0,
}: {
  dictionary: Dictionary;
  model: ChatConversationModel;
  composerHeight?: number;
}) {
  const chatCopy = dictionary.chatPage;
  const {
    apiOnline,
    attempted,
    getApprovalPending,
    getApprovalRecord,
    noSourcesSelected,
    bottomAnchorRef,
    onConnectApprovalPlugin,
    onApprovalDecision,
    onCreateApproval,
    onScrollToBottom,
    pendingActionPreviews,
    preferredApprovalConnector,
    preferredApprovalConnectorName,
    renderedMessages,
  } = model;
  const connectorNeedsUserAuth =
    Boolean(preferredApprovalConnector?.workspace_connector_ready) &&
    preferredApprovalConnector?.user_auth_ready === false;
  const connectorNeedsReconnect =
    connectorNeedsUserAuth &&
    (preferredApprovalConnector?.user_auth_status === "reconnect_required" ||
      preferredApprovalConnector?.user_auth_status === "revoked");
  const approvalReadyForImmediateExecution = Boolean(
    preferredApprovalConnector?.workspace_connector_ready &&
      preferredApprovalConnector?.user_auth_ready,
  );

  const pendingActionPreviewsByMessageId = new Map<string, typeof pendingActionPreviews>();

  pendingActionPreviews.forEach((preview) => {
    const current = pendingActionPreviewsByMessageId.get(preview.messageId) ?? [];
    current.push(preview);
    pendingActionPreviewsByMessageId.set(preview.messageId, current);
  });
  return (
    <div className="mx-auto flex w-full max-w-4xl flex-col gap-6">
      {renderedMessages.length === 0 ? (
        noSourcesSelected ? (
          <ConversationState
            icon={ShieldCheck}
            title={chatCopy.noSourcesTitle}
            body={chatCopy.noSourcesBody}
          />
        ) : !apiOnline && attempted ? (
          <ConversationState
            icon={MessageSquareText}
            title={chatCopy.offlineTitle}
            body={chatCopy.offlineBody}
          />
        ) : (
          <ConversationState
            icon={Radar}
            title={chatCopy.startStateTitle}
            body={chatCopy.startStateBody}
          />
        )
      ) : (
        <>
          {renderedMessages.map((entry, index) => (
            <div key={entry.id} className="contents">
              <MessageBubble
                align={entry.role === "user" ? "end" : "start"}
                tone={entry.role === "user" ? "user" : "assistant"}
                body={entry.content}
                createdAt={entry.createdAt}
                waiting={entry.waiting}
                waitingLabel={chatCopy.waitingForAnswer}
                messageId={entry.id}
                citations={entry.role === "assistant" ? entry.citations : undefined}
                meta={
                  entry.role === "assistant" && (!entry.waiting || entry.toolCalls.length > 0)
                    ? (
                      <AssistantMeta
                        messageId={entry.id}
                        citations={entry.citations}
                        toolCalls={entry.toolCalls}
                        debugData={entry.llmDebug}
                        data={{
                          generationProvider: entry.generationProvider,
                          generationModel: entry.generationModel,
                          generationUsage: entry.generationUsage,
                          responseDurationSeconds: entry.responseDurationSeconds,
                        }}
                        dictionary={dictionary}
                        onOpenLatestPanel={
                          index === renderedMessages.length - 1
                            ? () => onScrollToBottom?.("smooth")
                            : undefined
                        }
                      />
                      )
                    : undefined
                }
              />
              {entry.role === "assistant"
                ? (pendingActionPreviewsByMessageId.get(entry.id) ?? []).map((preview) => {
                    const approvalRecord = getApprovalRecord(preview.key);
                    const approvalPending = getApprovalPending(preview.key);
                    const approvalPluginLabel =
                      approvalRecord?.plugin_label ??
                      preview.pluginLabel ??
                      preferredApprovalConnector?.plugin_label ??
                      null;
                    const connectorReadyForCreate = Boolean(
                      !approvalRecord &&
                        preferredApprovalConnector &&
                        preferredApprovalConnector.workspace_connector_ready,
                    );
                    const connectorReadyForExecute = Boolean(
                      approvalRecord?.status === "approved" && approvalReadyForImmediateExecution,
                    );
                    const canApproveAndExecute = Boolean(
                      approvalRecord?.status === "pending" && approvalReadyForImmediateExecution,
                    );
                    const approvalStatusChipLabel =
                      connectorNeedsReconnect
                        ? buildApprovalConnectLabel({
                            reconnect: true,
                            pluginLabel: approvalPluginLabel,
                            fallback: chatCopy.approvalPreview.reconnectRequired,
                          })
                        : connectorNeedsUserAuth
                          ? buildApprovalConnectLabel({
                              reconnect: false,
                              pluginLabel: approvalPluginLabel,
                              fallback: chatCopy.approvalPreview.connectRequired,
                            })
                          : approvalRecord?.status === "pending"
                            ? chatCopy.approvalPreview.pendingLabel
                            : approvalRecord?.status === "approved"
                              ? chatCopy.approvalPreview.approvedLabel
                              : approvalRecord?.status === "executed"
                                ? chatCopy.approvalPreview.executedLabel
                                : approvalRecord?.status === "rejected"
                                  ? chatCopy.approvalPreview.rejectedLabel
                                  : approvalRecord?.status === "failed"
                                    ? chatCopy.approvalPreview.failedLabel
                                    : chatCopy.approvalPreview.notCreated;
                    const approvalTargetUrl = resolveApprovalTargetUrl(
                      approvalRecord,
                      preview.targetUrl ?? null,
                    );
                    const updateCards = buildApprovalUpdateCards(preview, chatCopy);

                    return (
                      <InlineApprovalPreview
                        key={preview.key}
                        title={buildApprovalCardTitle(approvalPluginLabel, chatCopy.approvalPreview.title)}
                        statusChipLabel={approvalStatusChipLabel}
                        updatesLabel={preview.summaryLabel}
                        updateCards={updateCards}
                        detailChips={[
                          {
                            label: chatCopy.approvalPreview.connectorLabel,
                            value:
                              preferredApprovalConnectorName ??
                              (approvalPluginLabel ? `No ${approvalPluginLabel} connector available` : chatCopy.approvalPreview.noConnector),
                          },
                          {
                            label: chatCopy.approvalPreview.targetLabel,
                            value: preview.targetValue,
                            href: approvalTargetUrl,
                          },
                          {
                            label: chatCopy.approvalPreview.actionLabel,
                            value: preview.actionValue,
                          },
                        ]}
                        connectLabel={
                          buildApprovalConnectLabel({
                            reconnect: connectorNeedsReconnect,
                            pluginLabel: approvalPluginLabel,
                            fallback:
                              connectorNeedsReconnect
                                ? chatCopy.approvalPreview.reconnectLabel
                                : chatCopy.approvalPreview.connectLabel,
                          })
                        }
                        createLabel={chatCopy.approvalPreview.createLabel}
                        approveAndExecuteActionLabel={chatCopy.approvalPreview.approveAndExecuteActionLabel}
                        rejectActionLabel={chatCopy.approvalPreview.rejectActionLabel}
                        executeActionLabel={chatCopy.approvalPreview.executeActionLabel}
                        busyLabel={chatCopy.approvalPreview.busyLabel}
                        canConnect={connectorNeedsUserAuth}
                        canCreate={connectorReadyForCreate}
                        canApproveAndExecute={canApproveAndExecute}
                        canReject={approvalRecord?.status === "pending"}
                        canExecute={connectorReadyForExecute}
                        pending={approvalPending}
                        onConnect={() => void onConnectApprovalPlugin()}
                        onCreate={(edits) => void onCreateApproval(preview.key, edits)}
                        onApproveAndExecute={(edits) => void onApprovalDecision(preview.key, "approve_execute", edits)}
                        onReject={() => void onApprovalDecision(preview.key, "reject", {})}
                        onExecute={(edits) => void onApprovalDecision(preview.key, "execute", edits)}
                      />
                    );
                  })
                : null}
            </div>
          ))}
        </>
      )}
      <div
        ref={bottomAnchorRef}
        aria-hidden="true"
        style={{
          height: 1,
          scrollMarginBottom: `${composerHeight + 32}px`,
        }}
      />
    </div>
  );
}
