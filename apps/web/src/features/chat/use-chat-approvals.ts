import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { refreshChatThreads } from "@/lib/chat-threads";
import {
  approveApproval,
  createApproval,
  executeApproval,
  rejectApproval,
  startUserPluginAuth,
  updateApproval,
  type ApprovalRecord,
} from "@/lib/api";
import type { Dictionary } from "@/lib/i18n";

import {
  applyApprovalPreviewEdits,
  type PendingActionPreview,
  selectPreferredApprovalConnector,
} from "./approvals/approval-helpers";
import {
  approvalConnectorsQueryKey,
  approvalConnectorsQueryOptions,
  approvalsQueryKey,
  approvalsQueryOptions,
} from "./approval-query";

type ApprovalDecisionAction = "approve_execute" | "reject" | "execute";

export function useChatApprovals({
  authCredentialsVersion,
  fallbackCurrentThreadApprovalId,
  devAuthActorId,
  pendingActionPreviews,
  threadId,
  chatCopy,
}: {
  authCredentialsVersion: number | string;
  fallbackCurrentThreadApprovalId?: string;
  devAuthActorId: string;
  pendingActionPreviews: PendingActionPreview[];
  threadId: string;
  chatCopy: Dictionary["chatPage"];
}) {
  const queryClient = useQueryClient();
  const [approvalRecordsByPreviewKey, setApprovalRecordsByPreviewKey] = useState<Record<string, ApprovalRecord>>({});
  const [approvalError, setApprovalError] = useState<string | null>(null);
  const [pendingPreviewKeys, setPendingPreviewKeys] = useState<string[]>([]);
  const approvalIds = useMemo(
    () =>
      Array.from(
        new Set(
          [
            ...pendingActionPreviews.map((preview) => preview.approvalId?.trim()).filter((value): value is string => Boolean(value)),
            fallbackCurrentThreadApprovalId?.trim(),
          ].filter((value): value is string => Boolean(value)),
        ),
      ),
    [fallbackCurrentThreadApprovalId, pendingActionPreviews],
  );
  const { data: approvalConnectors = [] } = useQuery(
    approvalConnectorsQueryOptions({
      enabled: pendingActionPreviews.length > 0,
    }),
  );
  const { data: approvals = [] } = useQuery(
    approvalsQueryOptions({
      authCredentialsVersion,
      approvalIds,
      devAuthActorId,
    }),
  );

  useEffect(() => {
    setApprovalRecordsByPreviewKey({});
    setApprovalError(null);
    setPendingPreviewKeys([]);
  }, [threadId]);

  useEffect(() => {
    const fallbackApproval =
      fallbackCurrentThreadApprovalId?.trim()
        ? approvals.find((approval) => approval.id === fallbackCurrentThreadApprovalId.trim()) ?? null
        : null;

    setApprovalRecordsByPreviewKey((current) => {
      const next: Record<string, ApprovalRecord> = {};
      let changed = false;

      pendingActionPreviews.forEach((preview, index) => {
        const persistedApprovalId = preview.approvalId?.trim();
        let restoredApproval = current[preview.key] ?? null;

        if (persistedApprovalId) {
          restoredApproval = approvals.find((approval) => approval.id === persistedApprovalId) ?? restoredApproval;
        } else if (index === pendingActionPreviews.length - 1 && fallbackApproval) {
          restoredApproval = fallbackApproval;
        }

        if (restoredApproval) {
          next[preview.key] = restoredApproval;
        }

        if (current[preview.key]?.id !== restoredApproval?.id || current[preview.key]?.status !== restoredApproval?.status) {
          changed = true;
        }
      });

      if (Object.keys(current).length !== Object.keys(next).length) {
        changed = true;
      }

      return changed ? next : current;
    });
  }, [approvals, fallbackCurrentThreadApprovalId, pendingActionPreviews]);

  const preferredApprovalConnector =
    selectPreferredApprovalConnector(approvalConnectors);

  function setPreviewPending(previewKey: string, pending: boolean) {
    setPendingPreviewKeys((current) =>
      pending ? (current.includes(previewKey) ? current : [...current, previewKey]) : current.filter((key) => key !== previewKey),
    );
  }

  function syncApprovalRecord(previewKey: string, nextApproval: ApprovalRecord) {
    setApprovalRecordsByPreviewKey((current) => ({
      ...current,
      [previewKey]: nextApproval,
    }));
    queryClient.setQueriesData<ApprovalRecord[]>({ queryKey: approvalsQueryKey }, (current) => {
      const next = current ?? [];
      return [nextApproval, ...next.filter((entry) => entry.id !== nextApproval.id)];
    });
  }

  async function handleCreateApproval(previewKey: string, edits: Record<string, string> = {}) {
    const pendingActionPreview = pendingActionPreviews.find((preview) => preview.key === previewKey);
    if (!pendingActionPreview || !preferredApprovalConnector) {
      return;
    }
    setApprovalError(null);
    setPreviewPending(previewKey, true);
    try {
      const approval = await createApproval({
        connectorId: preferredApprovalConnector.id,
        sessionId: threadId || undefined,
        toolName: pendingActionPreview.toolName,
        requestPayload: applyApprovalPreviewEdits(pendingActionPreview, edits),
      });
      syncApprovalRecord(previewKey, approval);
      await queryClient.invalidateQueries({ queryKey: approvalConnectorsQueryKey });
      await refreshChatThreads();
    } catch (error) {
      setApprovalError(error instanceof Error ? error.message : chatCopy.approvalPreview.createError);
    } finally {
      setPreviewPending(previewKey, false);
    }
  }

  async function handleApprovalDecision(previewKey: string, action: ApprovalDecisionAction, edits: Record<string, string> = {}) {
    const approvalRecord = approvalRecordsByPreviewKey[previewKey];
    if (!approvalRecord) {
      return;
    }
    setApprovalError(null);
    setPreviewPending(previewKey, true);
    try {
      if (action === "reject") {
        const rejectedApproval = await rejectApproval(approvalRecord.id, chatCopy.approvalPreview.rejectReason);
        syncApprovalRecord(previewKey, rejectedApproval);
      } else if (action === "approve_execute") {
        if (approvalRecord.status === "pending") {
          const preview = pendingActionPreviews.find((p) => p.key === previewKey);
          if (preview && Object.keys(edits).length > 0) {
            const updatedApproval = await updateApproval(approvalRecord.id, {
              requestPayload: applyApprovalPreviewEdits(preview, edits),
            });
            syncApprovalRecord(previewKey, updatedApproval);
          }
          const approvedApproval = await approveApproval(approvalRecord.id);
          syncApprovalRecord(previewKey, approvedApproval);
        }
        const executedApproval = await executeApproval(approvalRecord.id);
        syncApprovalRecord(previewKey, executedApproval);
      } else {
        const executedApproval = await executeApproval(approvalRecord.id);
        syncApprovalRecord(previewKey, executedApproval);
      }
      await refreshChatThreads();
    } catch {
      setApprovalError(chatCopy.approvalPreview.actionError);
    } finally {
      setPreviewPending(previewKey, false);
    }
  }

  async function handleConnectApprovalPlugin() {
    if (!preferredApprovalConnector || typeof window === "undefined") {
      return;
    }
    setApprovalError(null);
    try {
      const pluginId = preferredApprovalConnector.plugin_id;
      const pluginLabel = preferredApprovalConnector.plugin_label;
      const redirectUri = `${window.location.origin}/auth/callback?pluginId=${encodeURIComponent(pluginId)}&connectorId=${encodeURIComponent(preferredApprovalConnector.id)}&authMode=user`;
      window.sessionStorage.setItem(
        "user-plugin-auth-context",
        JSON.stringify({
          returnPath: window.location.pathname + window.location.search,
          threadId,
          connectorId: preferredApprovalConnector.id,
          pluginId,
          pluginLabel,
        }),
      );
      const response = await startUserPluginAuth(pluginId, preferredApprovalConnector.id, redirectUri);
      window.location.assign(response.authorization_url);
    } catch (error) {
      setApprovalError(error instanceof Error ? error.message : chatCopy.approvalPreview.connectError);
    }
  }

  return {
    approvalError,
    getApprovalPending: (previewKey: string) => pendingPreviewKeys.includes(previewKey),
    getApprovalRecord: (previewKey: string) => approvalRecordsByPreviewKey[previewKey] ?? null,
    onConnectApprovalPlugin: handleConnectApprovalPlugin,
    onApprovalDecision: handleApprovalDecision,
    onCreateApproval: handleCreateApproval,
    preferredApprovalConnector,
    setApprovalError,
  };
}
