from __future__ import annotations

import json
from dataclasses import dataclass
from uuid import UUID

from data_genie_shared.config_refs import ConfigReferenceError, resolve_string_value
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.approvals.secrets import SecretResolver
from app.approvals.transport import HttpTransport
from data_genie_plugin_base import CurrentActor
from data_genie_plugin_jira.api.user_oauth_credentials import refresh_jira_user_oauth_credential
from app.db.models import ActionApproval, Connector, ConnectorCredential, ConnectorStatus, ConnectorUserOAuthCredential


def _load_latest_connector_credential(session: Session, *, connector_id: UUID) -> ConnectorCredential | None:
    return session.execute(
        select(ConnectorCredential)
        .where(ConnectorCredential.connector_id == connector_id)
        .order_by(ConnectorCredential.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()


def _load_latest_user_jira_oauth_credential(
    session: Session,
    *,
    connector_id: UUID,
    user_id: UUID,
) -> ConnectorUserOAuthCredential | None:
    return session.execute(
        select(ConnectorUserOAuthCredential)
        .where(
            ConnectorUserOAuthCredential.connector_id == connector_id,
            ConnectorUserOAuthCredential.user_id == user_id,
            ConnectorUserOAuthCredential.provider == "jira",
        )
        .order_by(
            ConnectorUserOAuthCredential.updated_at.desc(),
            ConnectorUserOAuthCredential.created_at.desc(),
        )
        .limit(1)
    ).scalar_one_or_none()


def validate_jira_approval_request_payload(
    *,
    tool_name: str,
    request_payload: dict[str, object],
) -> dict[str, object]:
    issue_key = request_payload.get("issue_key")
    if not isinstance(issue_key, str) or not issue_key.strip():
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="issue_key is required.")
    normalized_issue_key = issue_key.strip()

    if tool_name == "jira_update_issue":
        operations = request_payload.get("operations")
        if not isinstance(operations, list) or len(operations) == 0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="operations must contain at least one Jira update.",
            )
        normalized_operations: list[dict[str, object]] = []

        for operation in operations:
            if not isinstance(operation, dict):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Each Jira update operation must be an object.",
                )
            operation_type = operation.get("type")
            if operation_type == "comment":
                comment_body = operation.get("comment_body")
                if not isinstance(comment_body, str) or not comment_body.strip():
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="comment operations require comment_body.",
                    )
                normalized_operations.append({"type": "comment", "comment_body": comment_body.strip()})
                continue
            if operation_type == "transition":
                transition_name = operation.get("transition_name")
                if not isinstance(transition_name, str) or not transition_name.strip():
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="transition operations require transition_name.",
                    )
                normalized_operations.append({"type": "transition", "transition_name": transition_name.strip()})
                continue
            if operation_type == "assign":
                account_id = operation.get("account_id")
                if account_id is not None and (not isinstance(account_id, str) or not account_id.strip()):
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="assign operations require a non-empty account_id or null.",
                    )
                normalized_operations.append(
                    {"type": "assign", "account_id": None if account_id is None else account_id.strip()}
                )
                continue
            if operation_type == "edit_fields":
                fields = operation.get("fields")
                if not isinstance(fields, dict) or len(fields) == 0:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="edit_fields operations require a non-empty fields object.",
                    )
                normalized_operations.append({"type": "edit_fields", "fields": fields})
                continue
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Unsupported Jira update operation type.",
            )

        return {
            "issue_key": normalized_issue_key,
            "operations": normalized_operations,
        }

    raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Unsupported tool.")


def build_jira_approval_connector_record(
    *,
    session: Session,
    connector: Connector,
    actor: CurrentActor,
) -> dict[str, object]:
    from data_genie_plugin_base.api_runtime import get_plugin_registry

    credential = _load_latest_connector_credential(session, connector_id=connector.id)
    user_credential = None
    if actor.user_id is not None:
        user_credential = _load_latest_user_jira_oauth_credential(
            session,
            connector_id=connector.id,
            user_id=actor.user_id,
        )
    workspace_connector_ready = connector.status == ConnectorStatus.ACTIVE and credential is not None
    plugin_metadata = get_plugin_registry().get_by_connector_type(connector.connector_type).metadata
    return {
        "id": str(connector.id),
        "plugin_id": plugin_metadata.plugin_id,
        "plugin_label": plugin_metadata.label,
        "name": connector.name,
        "status": connector.status.value,
        "has_credentials": credential is not None,
        "workspace_connector_ready": workspace_connector_ready,
        "user_auth_ready": bool(
            workspace_connector_ready
            and user_credential is not None
            and user_credential.status == "connected"
            and user_credential.revoked_at is None
        ),
        "user_auth_status": "missing" if user_credential is None else user_credential.status,
        "user_auth_display_name": None if user_credential is None else user_credential.display_name,
        "user_auth_last_verified_at": None if user_credential is None else user_credential.last_verified_at,
    }


@dataclass(slots=True)
class JiraApprovalExecutor:
    session: Session
    secret_resolver: SecretResolver
    transport: HttpTransport

    def execute(self, approval: ActionApproval) -> dict[str, object]:
        connector, access_token, base_url, resource_url, jira_account_id = self._load_execution_context(approval)
        if approval.tool_name == "jira_update_issue":
            return self._execute_jira_update_issue(
                approval=approval,
                connector=connector,
                access_token=access_token,
                base_url=base_url,
                resource_url=resource_url,
                jira_account_id=jira_account_id,
            )
        raise ValueError(f"Unsupported approval tool {approval.tool_name!r}.")

    def _load_execution_context(self, approval: ActionApproval) -> tuple[Connector, str, str, str, str | None]:
        connector_id = approval.request_payload_json.get("connector_id")
        if not isinstance(connector_id, str):
            raise ValueError("Approval payload is missing connector_id.")
        connector = self._get_jira_connector(UUID(connector_id))
        if approval.requested_by_user_id is None:
            raise ValueError("Approval is missing requested_by_user_id.")

        user_credential = _load_latest_user_jira_oauth_credential(
            self.session,
            connector_id=connector.id,
            user_id=approval.requested_by_user_id,
        )
        if user_credential is None or user_credential.status != "connected" or user_credential.revoked_at is not None:
            raise ValueError("Reconnect Jira before executing this action.")
        if not isinstance(user_credential.cloud_id, str) or not user_credential.cloud_id.strip():
            raise ValueError("Reconnect Jira before executing this action.")
        try:
            token_bundle = refresh_jira_user_oauth_credential(session=self.session, credential=user_credential)
        except Exception as exc:
            user_credential.status = "reconnect_required"
            user_credential.last_error = str(exc)
            self.session.add(user_credential)
            raise ValueError("Reconnect Jira before executing this action.") from exc
        resource_url = (
            user_credential.resource_url.strip()
            if isinstance(user_credential.resource_url, str) and user_credential.resource_url.strip()
            else _read_connector_base_url(connector)
        )
        return (
            connector,
            token_bundle.access_token,
            f"https://api.atlassian.com/ex/jira/{user_credential.cloud_id.strip()}",
            resource_url,
            user_credential.external_account_id,
        )

    def _execute_comment_operation(
        self,
        *,
        issue_key: str,
        comment_body: str,
        connector: Connector,
        access_token: str,
        base_url: str,
        resource_url: str,
        jira_account_id: str | None,
    ) -> dict[str, object]:
        if not issue_key.strip():
            raise ValueError("Approval payload is missing issue_key.")
        if not comment_body.strip():
            raise ValueError("Approval payload is missing comment_body.")

        response_status, response_body = self.transport.request(
            method="POST",
            url=f"{base_url}/rest/api/3/issue/{issue_key.strip()}/comment",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            body=json.dumps({"body": _build_jira_comment_adf(comment_body.strip())}).encode("utf-8"),
        )
        if response_status >= 400:
            raise ValueError(f"Jira comment execution failed with status={response_status}.")

        payload = json.loads(response_body.decode("utf-8")) if response_body else {}
        if not isinstance(payload, dict):
            payload = {}
        return {
            "connector_id": str(connector.id),
            "issue_key": issue_key.strip(),
            "comment_id": payload.get("id"),
            "comment_url": f"{resource_url.rstrip('/')}/browse/{issue_key.strip()}",
            "jira_account_id": jira_account_id,
        }

    def _execute_transition_operation(
        self,
        *,
        issue_key: str,
        transition_name: str,
        connector: Connector,
        access_token: str,
        base_url: str,
        resource_url: str,
        jira_account_id: str | None,
    ) -> dict[str, object]:
        if not issue_key.strip():
            raise ValueError("Approval payload is missing issue_key.")
        if not transition_name.strip():
            raise ValueError("Approval payload is missing transition_name.")

        issue_key = issue_key.strip()
        transition_name = transition_name.strip()
        transitions_status, transitions_body = self.transport.request(
            method="GET",
            url=f"{base_url}/rest/api/3/issue/{issue_key}/transitions",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            },
            body=None,
        )
        if transitions_status >= 400:
            raise ValueError(f"Jira transition lookup failed with status={transitions_status}.")

        transition_id = _resolve_jira_transition_id(transitions_body, transition_name)
        if transition_id is None:
            raise ValueError(f"Jira transition {transition_name!r} is not available for {issue_key}.")

        response_status, _response_body = self.transport.request(
            method="POST",
            url=f"{base_url}/rest/api/3/issue/{issue_key}/transitions",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            body=json.dumps({"transition": {"id": transition_id}}).encode("utf-8"),
        )
        if response_status >= 400:
            raise ValueError(f"Jira transition execution failed with status={response_status}.")

        return {
            "connector_id": str(connector.id),
            "issue_key": issue_key,
            "transition_id": transition_id,
            "transition_name": transition_name,
            "issue_url": f"{resource_url.rstrip('/')}/browse/{issue_key}",
            "jira_account_id": jira_account_id,
        }

    def _execute_jira_update_issue(
        self,
        *,
        approval: ActionApproval,
        connector: Connector,
        access_token: str,
        base_url: str,
        resource_url: str,
        jira_account_id: str | None,
    ) -> dict[str, object]:
        issue_key = approval.request_payload_json.get("issue_key")
        if not isinstance(issue_key, str) or not issue_key.strip():
            raise ValueError("Approval payload is missing issue_key.")

        executed_actions: list[str] = []
        result_payload: dict[str, object] = {
            "connector_id": str(connector.id),
            "issue_key": issue_key.strip(),
            "jira_account_id": jira_account_id,
            "executed_actions": executed_actions,
        }

        operations = approval.request_payload_json.get("operations")
        if not isinstance(operations, list) or not operations:
            raise ValueError("Approval payload is missing Jira update operations.")

        for operation in operations:
            if not isinstance(operation, dict):
                raise ValueError("Approval payload has an invalid Jira update operation.")
            operation_type = operation.get("type")

            if operation_type == "comment":
                comment_body = operation.get("comment_body")
                if not isinstance(comment_body, str):
                    raise ValueError("Approval payload has an invalid comment_body.")
                comment_result = self._execute_comment_operation(
                    issue_key=issue_key.strip(),
                    comment_body=comment_body,
                    connector=connector,
                    access_token=access_token,
                    base_url=base_url,
                    resource_url=resource_url,
                    jira_account_id=jira_account_id,
                )
                result_payload.update(comment_result)
                executed_actions.append("comment")
                continue

            if operation_type == "transition":
                transition_name = operation.get("transition_name")
                if not isinstance(transition_name, str):
                    raise ValueError("Approval payload has an invalid transition_name.")
                transition_result = self._execute_transition_operation(
                    issue_key=issue_key.strip(),
                    transition_name=transition_name,
                    connector=connector,
                    access_token=access_token,
                    base_url=base_url,
                    resource_url=resource_url,
                    jira_account_id=jira_account_id,
                )
                result_payload.update(transition_result)
                executed_actions.append("transition")
                continue

            if operation_type == "assign":
                account_id = operation.get("account_id")
                if account_id is not None and not isinstance(account_id, str):
                    raise ValueError("Approval payload has an invalid account_id.")
                assign_result = self._execute_jira_assign_issue(
                    issue_key=issue_key.strip(),
                    account_id=account_id,
                    connector=connector,
                    access_token=access_token,
                    base_url=base_url,
                    resource_url=resource_url,
                    jira_account_id=jira_account_id,
                )
                result_payload.update(assign_result)
                executed_actions.append("assign")
                continue

            if operation_type == "edit_fields":
                fields = operation.get("fields")
                if not isinstance(fields, dict):
                    raise ValueError("Approval payload has invalid fields.")
                edit_result = self._execute_jira_edit_fields(
                    issue_key=issue_key.strip(),
                    fields=fields,
                    connector=connector,
                    access_token=access_token,
                    base_url=base_url,
                    resource_url=resource_url,
                    jira_account_id=jira_account_id,
                )
                result_payload.update(edit_result)
                executed_actions.append("edit_fields")
                continue

            raise ValueError("Approval payload has an unsupported Jira update operation.")

        if not executed_actions:
            raise ValueError("Approval payload is missing Jira updates.")

        return result_payload

    def _execute_jira_assign_issue(
        self,
        *,
        issue_key: str,
        account_id: str | None,
        connector: Connector,
        access_token: str,
        base_url: str,
        resource_url: str,
        jira_account_id: str | None,
    ) -> dict[str, object]:
        if not issue_key.strip():
            raise ValueError("Approval payload is missing issue_key.")
        if account_id is not None and not isinstance(account_id, str):
            raise ValueError("Approval payload has an invalid account_id.")

        response_status, _response_body = self.transport.request(
            method="PUT",
            url=f"{base_url}/rest/api/3/issue/{issue_key.strip()}/assignee",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            body=json.dumps({"accountId": account_id}).encode("utf-8"),
        )
        if response_status >= 400:
            raise ValueError(f"Jira assignee update failed with status={response_status}.")

        return {
            "connector_id": str(connector.id),
            "issue_key": issue_key.strip(),
            "assigned_account_id": account_id,
            "issue_url": f"{resource_url.rstrip('/')}/browse/{issue_key.strip()}",
            "jira_account_id": jira_account_id,
        }

    def _execute_jira_edit_fields(
        self,
        *,
        issue_key: str,
        fields: dict[str, object],
        connector: Connector,
        access_token: str,
        base_url: str,
        resource_url: str,
        jira_account_id: str | None,
    ) -> dict[str, object]:
        if not issue_key.strip():
            raise ValueError("Approval payload is missing issue_key.")
        if len(fields) == 0:
            raise ValueError("Approval payload is missing fields.")

        response_status, _response_body = self.transport.request(
            method="PUT",
            url=f"{base_url}/rest/api/3/issue/{issue_key.strip()}",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            body=json.dumps({"fields": fields}).encode("utf-8"),
        )
        if response_status >= 400:
            raise ValueError(f"Jira field update failed with status={response_status}.")

        return {
            "connector_id": str(connector.id),
            "issue_key": issue_key.strip(),
            "updated_fields": fields,
            "issue_url": f"{resource_url.rstrip('/')}/browse/{issue_key.strip()}",
            "jira_account_id": jira_account_id,
        }

    def _get_jira_connector(self, connector_id: UUID) -> Connector:
        connector = self.session.get(Connector, connector_id)
        if connector is None:
            raise ValueError("Connector not found.")
        if connector.connector_type != "jira":
            raise ValueError("Only Jira connectors support approval-gated write actions.")
        return connector


def _build_jira_comment_adf(comment_body: str) -> dict[str, object]:
    return {
        "type": "doc",
        "version": 1,
        "content": [
            {
                "type": "paragraph",
                "content": [
                    {
                        "type": "text",
                        "text": comment_body,
                    }
                ],
            }
        ],
    }


def _resolve_jira_transition_id(response_body: bytes | None, transition_name: str) -> str | None:
    if not response_body:
        return None
    try:
        payload = json.loads(response_body.decode("utf-8"))
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    transitions = payload.get("transitions")
    if not isinstance(transitions, list):
        return None

    normalized_name = transition_name.strip().casefold()
    for transition in transitions:
        if not isinstance(transition, dict):
            continue
        transition_id = transition.get("id")
        name = transition.get("name")
        if (
            isinstance(transition_id, str)
            and transition_id.strip()
            and isinstance(name, str)
            and name.strip().casefold() == normalized_name
        ):
            return transition_id.strip()
    return None


def _read_connector_base_url(connector: Connector) -> str:
    try:
        base_url = resolve_string_value(connector.config_json.get("base_url"))
    except ConfigReferenceError:
        base_url = None
    if base_url is None:
        raise ValueError("Jira connector is missing base_url config.")
    return base_url.rstrip("/")
