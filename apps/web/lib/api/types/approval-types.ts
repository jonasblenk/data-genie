export type ApprovalRecord = {
  id: string;
  session_id: string | null;
  requested_by_user_id: string | null;
  status: "pending" | "approved" | "rejected" | "executed" | "failed";
  tool_name: string;
  connector_id?: string | null;
  plugin_id?: string | null;
  plugin_label?: string | null;
  request_payload_json: Record<string, unknown>;
  result_payload_json: Record<string, unknown>;
  approved_by_user_id: string | null;
  approved_at: string | null;
  executed_at: string | null;
  error_message: string | null;
  created_at: string;
};

export type ApprovalConnectorRecord = {
  id: string;
  plugin_id: string;
  plugin_label: string;
  name: string;
  status: string;
  has_credentials: boolean;
  workspace_connector_ready: boolean;
  user_auth_ready: boolean;
  user_auth_status: "missing" | "connected" | "reconnect_required" | "revoked" | string;
  user_auth_display_name: string | null;
  user_auth_last_verified_at: string | null;
};

export type UserPluginConnectionRecord = {
  plugin_id: string;
  plugin_label: string;
  connector_id: string;
  connector_name: string;
  connector_status: string;
  workspace_connector_ready: boolean;
  user_auth_ready: boolean;
  user_auth_status: "missing" | "connected" | "reconnect_required" | "revoked" | string;
  external_account_display_name: string | null;
  external_account_email: string | null;
  external_account_id: string | null;
  last_verified_at: string | null;
};
