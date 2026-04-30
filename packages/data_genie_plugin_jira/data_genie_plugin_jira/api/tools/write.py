from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, cast
from uuid import UUID

from data_genie_plugin_base import CurrentActor
from app.chat.tool_schemas import ToolExecutionResult
from data_genie_plugin_base import ConnectorType

if TYPE_CHECKING:
    from app.approvals.service import ApprovalService


@dataclass(slots=True)
class JiraWriteActionTool:
    approval_service: "ApprovalService"
    connector_type: ConnectorType = "jira"

    name: str = "jira_update_issue"

    def execute(
        self,
        *,
        actor: CurrentActor,
        request_id: str,
        query: str,
        arguments: dict[str, object],
    ) -> ToolExecutionResult:
        session_id = arguments.get("session_id")
        resolved_session_id = UUID(session_id) if isinstance(session_id, str) and session_id.strip() else None
        request_payload = {key: value for key, value in arguments.items() if key not in {"tool_name", "session_id"}}
        approval = self.approval_service.create_chat_tool_approval(
            session_id=resolved_session_id,
            tool_name="jira_update_issue",
            request_payload=request_payload,
            actor=actor,
            request_id=request_id,
        )
        request_payload_json = cast(dict[str, object], approval["request_payload_json"])
        issue_key = str(request_payload_json.get("issue_key") or "").strip()
        summary = f"Created pending approval for Jira update on {issue_key}."
        return ToolExecutionResult(
            result_summary=summary,
            approval_id=str(approval["id"]),
            approval_status=str(approval["status"]),
            source_url=cast(str | None, approval.get("source_url")),
            display_payload=build_jira_approval_preview_payload(
                request_payload_json=request_payload_json,
                source_url=cast(str | None, approval.get("source_url")),
            ),
        )


def build_jira_approval_preview_payload(
    *,
    request_payload_json: dict[str, object],
    source_url: str | None,
) -> dict[str, object]:
    issue_key = str(request_payload_json.get("issue_key") or "").strip()
    operations_payload = request_payload_json.get("operations")
    operations: list[dict[str, object]] = []
    if isinstance(operations_payload, list):
        for index, operation in enumerate(operations_payload):
            if not isinstance(operation, dict):
                continue
            operation_type = str(operation.get("type") or "").strip()
            if operation_type == "comment":
                comment_body = str(operation.get("comment_body") or "").strip()
                if comment_body:
                    operations.append(
                        {
                            "id": f"comment:{index}",
                            "type": "comment",
                            "value": comment_body,
                            "editable": True,
                            "payload": {"type": "comment", "comment_body": comment_body},
                        }
                    )
                continue
            if operation_type == "transition":
                transition_name = str(operation.get("transition_name") or "").strip()
                if transition_name:
                    operations.append(
                        {
                            "id": f"transition:{index}",
                            "type": "transition",
                            "value": transition_name,
                            "editable": False,
                            "payload": {"type": "transition", "transition_name": transition_name},
                        }
                    )
                continue
            if operation_type == "assign":
                account_id = operation.get("account_id")
                normalized_account_id = (
                    account_id.strip() if isinstance(account_id, str) and account_id.strip() else None
                )
                operations.append(
                    {
                        "id": f"assign:{index}",
                        "type": "assign",
                        "value": normalized_account_id,
                        "editable": False,
                        "payload": {"type": "assign", "account_id": normalized_account_id},
                    }
                )
                continue
            if operation_type == "edit_fields":
                fields = operation.get("fields")
                if isinstance(fields, dict) and fields:
                    operations.append(
                        {
                            "id": f"edit_fields:{index}",
                            "type": "edit_fields",
                            "value": ", ".join(str(key) for key in fields.keys()),
                            "editable": False,
                            "payload": {"type": "edit_fields", "fields": fields},
                        }
                    )

    return {
        "approval_preview": {
            "target_value": issue_key or None,
            "target_url": source_url,
            "request_payload": {
                "issue_key": issue_key or None,
                "operations": [
                    cast(dict[str, object], operation["payload"])
                    for operation in operations
                    if isinstance(operation.get("payload"), dict)
                ],
            },
            "operations": operations,
        }
    }
