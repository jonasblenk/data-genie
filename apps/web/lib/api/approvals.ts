import { apiJsonFetch, createJsonGet, createJsonPost } from "./core";
import type { ApprovalConnectorRecord, ApprovalRecord } from "./types";

export const listApprovalConnectors = createJsonGet<ApprovalConnectorRecord[]>(
  "/api/approvals/connectors",
  "Approval connector list is not available.",
);

export const listApprovals = createJsonGet<ApprovalRecord[]>("/api/approvals", "Approvals API is not available.");

export async function createApproval(input: {
  connectorId: string;
  sessionId?: string;
  toolName: string;
  requestPayload: Record<string, unknown>;
}) {
  return apiJsonFetch<ApprovalRecord>("/api/approvals", {
    method: "POST",
    cache: "no-store",
    body: {
      connector_id: input.connectorId,
      session_id: input.sessionId,
      tool_name: input.toolName,
      request_payload: input.requestPayload,
    },
  }, "Approval request could not be created.");
}

export async function updateApproval(
  approvalId: string,
  input: {
    requestPayload: Record<string, unknown>;
  },
) {
  return apiJsonFetch<ApprovalRecord>(`/api/approvals/${approvalId}`, {
    method: "PATCH",
    cache: "no-store",
    body: { request_payload: input.requestPayload },
  }, "Approval could not be updated.");
}

export async function approveApproval(approvalId: string, reason?: string) {  return postApprovalDecision(`/api/approvals/${approvalId}/approve`, reason);
}

export async function rejectApproval(approvalId: string, reason?: string) {
  return postApprovalDecision(`/api/approvals/${approvalId}/reject`, reason);
}

export const executeApproval = (approvalId: string) =>
  createJsonPost<ApprovalRecord>(`/api/approvals/${approvalId}/execute`, "Approved action could not be executed.")();

function postApprovalDecision(path: string, reason?: string) {
  return createJsonPost<ApprovalRecord>(path, "Approval state could not be updated.")({
    reason: reason ?? null,
  });
}
