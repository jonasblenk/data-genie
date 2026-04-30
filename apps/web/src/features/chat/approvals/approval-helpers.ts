import type {
  ApprovalConnectorRecord,
  ApprovalRecord,
  ChatCitationRecord,
  ChatToolCallRecord,
} from "@/lib/api";
import type { Dictionary } from "@/lib/i18n";
import type { CompactCitationListItem } from "@/components/compact-citation-list";
import type { ChatRenderMessage } from "../chat-message-types";

export type PendingActionPreview = {
  key: string;
  messageId: string;
  approvalId: string | null;
  toolName: string;
  pluginId?: string | null;
  pluginLabel?: string | null;
  issueKey?: string | null;
  commentBody?: string | null;
  transitionName?: string | null;
  operations?: ApprovalActionOperation[];
  requestPayload?: Record<string, unknown>;
  actionValue: string;
  targetValue: string;
  targetUrl: string | null;
  summaryLabel: string;
  summaryValue: string;
};

export type ApprovalActionOperation =
  {
    id?: string;
    type: string;
    label?: string;
    value?: string;
    editable?: boolean;
    payload?: Record<string, unknown>;
    commentBody?: string;
    transitionName?: string;
    accountId?: string | null;
    fields?: Record<string, unknown>;
  };

export function isApprovalActionToolCall(toolCall: Pick<ChatToolCallRecord, "toolName" | "pluginId" | "toolKind">) {
  return toolCall.toolKind === "write";
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object";
}

function normalizeGenericApprovalActionOperation(operation: unknown): ApprovalActionOperation | null {
  if (!isRecord(operation) || typeof operation.type !== "string") {
    return null;
  }
  const payload = isRecord(operation.payload) ? operation.payload : undefined;
  return {
    id: typeof operation.id === "string" ? operation.id : undefined,
    type: operation.type,
    label: typeof operation.label === "string" ? operation.label : undefined,
    value:
      typeof operation.value === "string"
        ? operation.value
        : operation.value === null || operation.value === undefined
          ? undefined
          : String(operation.value),
    editable: typeof operation.editable === "boolean" ? operation.editable : undefined,
    payload,
    commentBody: typeof operation.commentBody === "string" ? operation.commentBody : undefined,
    transitionName: typeof operation.transitionName === "string" ? operation.transitionName : undefined,
    accountId: typeof operation.accountId === "string" ? operation.accountId : null,
    fields: isRecord(operation.fields) ? operation.fields : undefined,
  };
}

function normalizeApprovalActionOperation(
  operation: unknown,
  t: ReturnType<typeof import("@/lib/i18n").getDictionary>["chatPage"],
  index: number,
): ApprovalActionOperation | null {
  if (!isRecord(operation) || typeof operation.type !== "string") {
    return null;
  }

  if (operation.type === "comment" && typeof operation.comment_body === "string" && operation.comment_body.trim()) {
    return {
      id: `comment:${index}`,
      type: "comment",
      label: t.approvalPreview.commentPreviewLabel,
      value: operation.comment_body.trim(),
      editable: true,
      payload: { type: "comment", comment_body: operation.comment_body.trim() },
    };
  }

  if (operation.type === "transition" && typeof operation.transition_name === "string" && operation.transition_name.trim()) {
    return {
      id: `transition:${index}`,
      type: "transition",
      label: t.approvalPreview.transitionPreviewLabel,
      value: operation.transition_name.trim(),
      editable: false,
      payload: { type: "transition", transition_name: operation.transition_name.trim() },
    };
  }

  if (operation.type === "assign") {
    const accountId = typeof operation.account_id === "string" && operation.account_id.trim() ? operation.account_id.trim() : null;
    return {
      id: `assign:${index}`,
      type: "assign",
      label: t.approvalPreview.assignPreviewLabel,
      value: accountId ?? t.approvalPreview.unassignedValue,
      editable: false,
      payload: { type: "assign", account_id: accountId },
    };
  }

  if (operation.type === "edit_fields" && isRecord(operation.fields)) {
    return {
      id: `edit_fields:${index}`,
      type: "edit_fields",
      label: t.approvalPreview.editFieldsPreviewLabel,
      value: Object.keys(operation.fields).join(", "),
      editable: false,
      payload: { type: "edit_fields", fields: operation.fields },
    };
  }

  return null;
}

function getToolCallApprovalPreview(toolCall: ChatToolCallRecord) {
  if (!isRecord(toolCall.result)) {
    return null;
  }
  const directPreview = toolCall.result.approval_preview;
  if (isRecord(directPreview)) {
    return directPreview;
  }
  const displayPayload = toolCall.result.display_payload;
  if (!isRecord(displayPayload)) {
    return null;
  }
  const displayPreview = displayPayload.approval_preview;
  return isRecord(displayPreview) ? displayPreview : null;
}

function resolveApprovalActionValue(
  operations: ApprovalActionOperation[],
  t: ReturnType<typeof import("@/lib/i18n").getDictionary>["chatPage"],
) {
  if (operations.length === 0) {
    return t.approvalPreview.multiActionValue;
  }
  return operations.length > 1
    ? t.approvalPreview.multiActionValue
    : operations[0]?.type === "transition"
      ? t.approvalPreview.transitionActionValue
      : operations[0]?.type === "assign"
        ? t.approvalPreview.assignActionValue
        : operations[0]?.type === "edit_fields"
          ? t.approvalPreview.editFieldsActionValue
          : t.approvalPreview.commentActionValue;
}

function buildPreviewFromEnvelope(
  {
    messageId,
    toolCall,
    index,
    previewEnvelope,
    t,
  }: {
    messageId: string;
    toolCall: ChatToolCallRecord;
    index: number;
    previewEnvelope: Record<string, unknown>;
    t: ReturnType<typeof import("@/lib/i18n").getDictionary>["chatPage"];
  },
): PendingActionPreview {
  const targetValue =
    typeof previewEnvelope.target_value === "string" && previewEnvelope.target_value.trim()
      ? previewEnvelope.target_value.trim()
      : t.approvalPreview.unknownTarget;
  const targetUrl =
    typeof previewEnvelope.target_url === "string" && previewEnvelope.target_url.trim()
      ? previewEnvelope.target_url.trim()
      : toolCall.sourceUrl ?? null;
  const operations = Array.isArray(previewEnvelope.operations)
    ? previewEnvelope.operations.flatMap((operation) => {
        const normalized = normalizeGenericApprovalActionOperation(operation);
        return normalized ? [normalized] : [];
      })
    : [];
  const requestPayload =
    isRecord(previewEnvelope.request_payload)
      ? previewEnvelope.request_payload
      : {
          operations: operations.map((operation) => operation.payload ?? { type: operation.type }),
        };
  const summaryParts = operations.map((operation) => {
    const label =
      operation.label ??
      (operation.type === "comment"
        ? t.approvalPreview.commentPreviewLabel
        : operation.type === "transition"
          ? t.approvalPreview.transitionPreviewLabel
          : operation.type === "assign"
            ? t.approvalPreview.assignPreviewLabel
            : operation.type === "edit_fields"
              ? t.approvalPreview.editFieldsPreviewLabel
              : operation.type);
    const value = operation.value ?? "";
    return value ? `${label}: ${value}` : label;
  });

  return {
    key:
      toolCall.approvalId?.trim() ||
      toolCall.id?.trim() ||
      `${messageId}:${index}:${toolCall.toolName}:${targetValue}`,
    messageId,
    approvalId: toolCall.approvalId ?? null,
    pluginId: toolCall.pluginId ?? null,
    pluginLabel: toolCall.pluginLabel ?? null,
    toolName: toolCall.toolName,
    issueKey: null,
    commentBody:
      operations.length === 1 && operations[0]?.type === "comment"
        ? (operations[0].value ?? null)
        : null,
    transitionName:
      operations.length === 1 && operations[0]?.type === "transition"
        ? (operations[0].value ?? null)
        : null,
    operations,
    requestPayload,
    actionValue: resolveApprovalActionValue(operations, t),
    targetValue,
    targetUrl,
    summaryLabel: t.approvalPreview.updatePreviewLabel,
    summaryValue: summaryParts.join("\n"),
  };
}

export function buildPendingActionPreviews(
  messages: ChatRenderMessage[],
  t: ReturnType<typeof import("@/lib/i18n").getDictionary>["chatPage"],
): PendingActionPreview[] {
  const previews: PendingActionPreview[] = [];

  messages.forEach((message) => {
    message.toolCalls.forEach((toolCall, index) => {
      if (!isApprovalActionToolCall(toolCall)) {
        return;
      }

      const previewEnvelope = getToolCallApprovalPreview(toolCall);
      if (previewEnvelope) {
        previews.push(
          buildPreviewFromEnvelope({
            messageId: message.id,
            toolCall,
            index,
            previewEnvelope,
            t,
          }),
        );
        return;
      }

      const issueKey = typeof toolCall.arguments.issue_key === "string" ? toolCall.arguments.issue_key.trim() : "";
      const previewBase = {
        key:
          toolCall.approvalId?.trim() ||
          toolCall.id?.trim() ||
          `${message.id}:${index}:${toolCall.toolName}:${issueKey}`,
        messageId: message.id,
        approvalId: toolCall.approvalId ?? null,
        pluginId: toolCall.pluginId ?? null,
        pluginLabel: toolCall.pluginLabel ?? null,
        targetValue: issueKey || t.approvalPreview.unknownTarget,
        targetUrl: toolCall.sourceUrl ?? null,
      };
      const operations: ApprovalActionOperation[] = Array.isArray(toolCall.arguments.operations)
        ? toolCall.arguments.operations.flatMap((operation, operationIndex) => {
            const normalized = normalizeApprovalActionOperation(operation, t, operationIndex);
            return normalized ? [normalized] : [];
          })
        : [];
      const summaryParts = operations.map((operation) => `${operation.label}: ${operation.value}`);
      previews.push({
        ...previewBase,
        toolName: toolCall.toolName,
        issueKey: issueKey || null,
        commentBody:
          operations.length === 1 && operations[0]?.type === "comment"
            ? (operations[0].value ?? null)
            : null,
        transitionName:
          operations.length === 1 && operations[0]?.type === "transition"
            ? (operations[0].value ?? null)
            : null,
        operations,
        requestPayload: {
          issue_key: issueKey || null,
          operations: operations.map((operation) => operation.payload),
        },
        actionValue: resolveApprovalActionValue(operations, t),
        summaryLabel: t.approvalPreview.updatePreviewLabel,
        summaryValue: summaryParts.join("\n"),
      });
    });
  });

  return previews;
}

export function applyApprovalPreviewEdits(
  preview: PendingActionPreview,
  edits: Record<string, string>,
): Record<string, unknown> {
  const baseRequestPayload = preview.requestPayload ?? {
    operations: preview.operations?.map((operation) => operation.payload) ?? [],
  };
  if (!preview.operations?.length || Object.keys(edits).length === 0) {
    return baseRequestPayload;
  }

  return {
    ...baseRequestPayload,
    operations: preview.operations.map((operation, index) => {
      const operationId = "id" in operation && typeof operation.id === "string" ? operation.id : `${operation.type}:${index}`;
      const editedValue = edits[operationId] ?? edits[`${operation.type}:${index}`];
      if (editedValue === undefined) {
        if ("payload" in operation && operation.payload) {
          return operation.payload;
        }
        return operation.type === "comment"
          ? { type: "comment", comment_body: operation.commentBody }
          : operation.type === "transition"
            ? { type: "transition", transition_name: operation.transitionName }
            : operation.type === "assign"
              ? { type: "assign", account_id: operation.accountId }
              : { type: "edit_fields", fields: operation.fields };
      }
      if (operation.type === "comment") {
        return { type: "comment", comment_body: editedValue };
      }
      if ("payload" in operation && operation.payload) {
        return operation.payload;
      }
      return operation.type === "transition"
        ? { type: "transition", transition_name: operation.transitionName }
        : operation.type === "assign"
          ? { type: "assign", account_id: operation.accountId }
          : { type: "edit_fields", fields: operation.fields };
    }),
  };
}

export function formatApprovalActionToolCallTitle(
  toolCall: ChatToolCallRecord,
  t: ReturnType<typeof import("@/lib/i18n").getDictionary>["chatPage"],
) {
  if (toolCall.toolKind !== "write") {
    return toolCall.pluginLabel
      ? `${toolCall.pluginLabel} action`
      : t.approvalPreview.title;
  }
  const previewEnvelope = getToolCallApprovalPreview(toolCall);
  if (previewEnvelope) {
    const targetValue =
      typeof previewEnvelope.target_value === "string" && previewEnvelope.target_value.trim()
        ? previewEnvelope.target_value.trim()
        : null;
    const operations = Array.isArray(previewEnvelope.operations)
      ? previewEnvelope.operations.flatMap((operation) => {
          const normalized = normalizeGenericApprovalActionOperation(operation);
          return normalized ? [normalized] : [];
        })
      : [];
    const actionValue = resolveApprovalActionValue(operations, t);
    return targetValue ? `${actionValue} · ${targetValue}` : actionValue;
  }
  const issueKey =
    typeof toolCall.arguments.issue_key === "string" && toolCall.arguments.issue_key.trim()
      ? toolCall.arguments.issue_key.trim()
      : null;
  const operations: ApprovalActionOperation[] = Array.isArray(toolCall.arguments.operations)
    ? toolCall.arguments.operations.flatMap((operation, operationIndex) => {
        const normalized = normalizeApprovalActionOperation(operation, t, operationIndex);
        return normalized ? [normalized] : [];
      })
    : [];

  const actionValue = resolveApprovalActionValue(operations, t);

  return issueKey ? `${actionValue} · ${issueKey}` : actionValue;
}

export function selectPreferredApprovalConnector(connectors: ApprovalConnectorRecord[]) {
  return (
    connectors.find(
      (connector) => connector.status === "active" && connector.workspace_connector_ready && connector.user_auth_ready,
    ) ??
    connectors.find((connector) => connector.status === "active" && connector.workspace_connector_ready) ??
    connectors.find((connector) => connector.status === "active" && connector.has_credentials) ??
    connectors.find((connector) => connector.workspace_connector_ready) ??
    connectors.find((connector) => connector.has_credentials) ??
    connectors[0] ??
    null
  );
}

export function resolveApprovalTargetUrl(
  approval: ApprovalRecord | null,
  fallbackUrl: string | null = null,
) {
  if (approval) {
    if (typeof approval.result_payload_json.comment_url === "string" && approval.result_payload_json.comment_url.trim()) {
      return approval.result_payload_json.comment_url;
    }
    if (typeof approval.result_payload_json.issue_url === "string" && approval.result_payload_json.issue_url.trim()) {
      return approval.result_payload_json.issue_url;
    }
  }
  return fallbackUrl;
}

export function buildSourceItems({
  citations,
  toolCalls,
  dictionary,
  t,
  messageId,
}: {
  citations: ChatCitationRecord[];
  toolCalls: ChatToolCallRecord[];
  dictionary: Dictionary;
  t: ReturnType<typeof import("@/lib/i18n").getDictionary>["chatPage"];
  messageId: string;
}) {
  const items = new Map<string, CompactCitationListItem>();
  const citationTargetIds: string[] = [];

  citations.forEach((citation, index) => {
    const key =
      citation.document_id?.trim() ||
      citation.source_url?.trim() ||
      `${citation.connector_type}:${citation.title.trim().toLowerCase()}:${citation.chunk_id}`;
    citationTargetIds[index] = key;
    const citationScore = typeof citation.score === "number" ? citation.score : undefined;
    const citationSource =
      citation.connector_type in dictionary.connectorTypes
        ? dictionary.connectorTypes[citation.connector_type as keyof Dictionary["connectorTypes"]]
        : citation.connector_type;

    if (!items.has(key)) {
      items.set(key, {
        id: key,
        title: citation.title,
        source: citationSource,
        sourceUrl: citation.source_url,
        anchorId: `chat-citation-${messageId}-${index + 1}`,
        badges: citationScore === undefined ? [] : [{ label: t.citationMeta.score, value: citationScore }],
      });
      return;
    }

    const existing = items.get(key);
    if (!existing) {
      return;
    }

    if (!existing.sourceUrl && citation.source_url) {
      existing.sourceUrl = citation.source_url;
    }
    if (!existing.anchorId) {
      existing.anchorId = `chat-citation-${messageId}-${index + 1}`;
    }

    const currentScoreBadge = existing.badges?.find((badge) => badge.label === t.citationMeta.score);
    if (citationScore !== undefined && (!currentScoreBadge || Number(citationScore) > Number(currentScoreBadge.value ?? Number.NEGATIVE_INFINITY))) {
      existing.badges = [
        ...(existing.badges ?? []).filter((badge) => badge.label !== t.citationMeta.score),
        { label: t.citationMeta.score, value: citationScore },
      ];
    }
  });

  toolCalls.forEach((toolCall, index) => {
    const key =
      toolCall.documentId?.trim() ||
      toolCall.sourceUrl?.trim() ||
      `${toolCall.connectorType}:${(toolCall.title ?? t.toolCallFallbackTitle).trim().toLowerCase()}:${toolCall.toolName}:${index}`;

    const source =
      dictionary.connectorTypes[toolCall.connectorType as keyof Dictionary["connectorTypes"]] ??
      toolCall.connectorType;
    const title = toolCall.title ?? t.toolCallFallbackTitle;
    const existing = items.get(key);

    if (!existing) {
      items.set(key, {
        id: key,
        title,
        source,
        sourceUrl: toolCall.sourceUrl,
        badges: [{ label: t.toolCallMeta.toolChip }],
      });
      return;
    }

    if (!existing.sourceUrl && toolCall.sourceUrl) {
      existing.sourceUrl = toolCall.sourceUrl;
    }
    if (!existing.badges?.some((badge) => badge.label === t.toolCallMeta.toolChip)) {
      existing.badges = [...(existing.badges ?? []), { label: t.toolCallMeta.toolChip }];
    }
  });

  return {
    items: Array.from(items.values()),
    citationTargetIds,
  };
}
