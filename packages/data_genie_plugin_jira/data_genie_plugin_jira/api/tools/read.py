from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import cast
import json
from typing import Any
from uuid import UUID

from data_genie_shared.config_refs import ConfigReferenceError, resolve_string_value
from data_genie_shared.parsing import read_string as _read_string
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.approvals.secrets import SecretResolver
from app.approvals.transport import HttpTransport
from data_genie_plugin_base import CurrentActor
from app.chat.providers import LiveDocumentContext
from app.chat.tool_schemas import ToolExecutionResult
from data_genie_plugin_jira.api.oauth import (
    JIRA_REFRESH_TOKEN_CREDENTIAL_KIND,
    build_jira_oauth_api_base_url,
)
from data_genie_plugin_jira.api.oauth_credentials import refresh_jira_connector_credential
from data_genie_plugin_base import ConnectorType
from app.db.models import (
    AuditActorType,
    AuditEvent,
    AuditSeverity,
    Connector,
    ConnectorCredential,
    DocumentChunk,
    DocumentStatus,
    SourceDocument,
)
from data_genie_plugin_jira.api.acl import JiraAclAuthorizer

MAX_JIRA_DESCRIPTION_CHARACTERS = 2000
MAX_JIRA_COMMENT_COUNT = 5
MAX_JIRA_COMMENT_CHARACTERS = 400
MAX_JIRA_SUBTASK_COUNT = 8


@dataclass(frozen=True, slots=True)
class AuthorizedJiraIssue:
    connector_id: UUID
    document_id: UUID
    external_id: str
    title: str
    source_url: str | None
    connector_config: dict[str, Any]
    credential_auth_kind: str
    credential_env_ref: str | None
    credential_value: str | None = None


@dataclass(slots=True)
class JiraIssueReadTool:
    session: Session
    secret_resolver: SecretResolver
    transport: HttpTransport
    session_factory: Callable[[], Session] | None = None
    request_timeout_seconds: float = 30.0
    max_parallel_workers: int = 4

    name: str = "jira_read_issue"
    connector_type: ConnectorType = "jira"

    def _load_latest_connector_credential(self, *, connector_id: UUID) -> ConnectorCredential | None:
        return self.session.execute(
            select(ConnectorCredential)
            .where(ConnectorCredential.connector_id == connector_id)
            .order_by(ConnectorCredential.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()

    def read_issue(
        self,
        *,
        document_id: UUID,
        principal_ids: list[str] | tuple[str, ...],
        actor: CurrentActor,
        request_id: str,
        citation_index: int,
        query: str,
    ) -> LiveDocumentContext:
        issue = self._load_authorized_issue(
            document_id=document_id,
            actor=actor,
            principal_ids=principal_ids,
        )
        access_token, api_base_url = self._resolve_access_token_and_base_url(issue)
        response_status, response_body = self.transport.request(
            method="GET",
            url=f"{api_base_url}/rest/api/3/issue/{issue.external_id}",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            },
            body=None,
        )
        if response_status >= 400:
            raise ValueError(f"Jira live issue read failed with status={response_status}.")

        payload = json.loads(response_body.decode("utf-8")) if response_body else {}
        if not isinstance(payload, dict):
            raise ValueError("Jira live issue read returned an invalid payload.")

        content = _format_issue_payload(payload)
        live_context = LiveDocumentContext(
            tool_name=self.name,
            connector_type=self.connector_type,
            title=issue.title,
            source_url=issue.source_url,
            content=content,
            citation_indices=(citation_index,),
        )
        self.session.add(
            AuditEvent(
                event_name="chat.tool_call.executed",
                actor_type=AuditActorType.USER,
                actor_id=actor.email,
                severity=AuditSeverity.INFO,
                request_id=request_id,
                target_type="source_document",
                target_id=str(issue.document_id),
                metadata_json={
                    "tool_name": self.name,
                    "connector_id": str(issue.connector_id),
                    "connector_type": self.connector_type,
                    "document_id": str(issue.document_id),
                    "external_id": issue.external_id,
                    "citation_index": citation_index,
                    "query": query,
                    "content_length": len(content),
                },
            )
        )
        return live_context

    def execute(
        self,
        *,
        actor: CurrentActor,
        request_id: str,
        query: str,
        arguments: dict[str, object],
    ):
        document_id = arguments.get("document_id")
        if not isinstance(document_id, str) or not document_id.strip():
            raise ValueError("Jira read tool requires document_id.")
        try:
            document_uuid = UUID(document_id)
        except ValueError:
            raise ValueError(
                f"Invalid document_id '{document_id}'. Pass the document_id UUID from a prior search result, not a Jira issue key or URL ID."
            )
        citation_index = arguments.get("citation_index", 1)
        resolved_citation_index = citation_index if isinstance(citation_index, int) and citation_index > 0 else 1
        live_context = self.read_issue(
            document_id=document_uuid,
            principal_ids=tuple(actor.principal_ids),
            actor=actor,
            request_id=request_id,
            query=query,
            citation_index=resolved_citation_index,
        )
        return ToolExecutionResult(
            live_context=live_context,
            live_contexts=(live_context,),
            document_id=document_uuid,
            title=live_context.title,
            source_url=live_context.source_url,
            result_summary=f"Read live Jira issue content for {live_context.title}.",
        )
    def _load_authorized_issue(
        self,
        *,
        document_id: UUID,
        actor: CurrentActor,
        principal_ids: list[str] | tuple[str, ...],
    ) -> AuthorizedJiraIssue:
        if actor.user_id is None:
            raise ValueError("Persisted actor is required for Jira live reads.")

        row = (
            self.session.execute(
                select(SourceDocument, Connector)
                .join(Connector, Connector.id == SourceDocument.connector_id)
                .where(SourceDocument.id == document_id)
                .where(SourceDocument.status == DocumentStatus.ACTIVE)
                .where(Connector.connector_type == "jira")
                .limit(1)
            )
            .first()
        )
        if row is None:
            raise ValueError("Authorized Jira issue was not found.")

        source_document, connector = row
        credential = self._load_latest_connector_credential(connector_id=connector.id)
        if credential is None:
            raise ValueError("Authorized Jira issue was not found.")
        authorizer = JiraAclAuthorizer(self.session)
        decision = authorizer.evaluate(
            connector_id=connector.id,
            user_id=actor.user_id,
            user_email=getattr(actor, "email", None),
            document_metadata=dict(source_document.metadata_json or {}),
            chunk_metadata=None,
        )
        if not decision.allowed and not self._is_legacy_authorized(
            document_id=document_id,
            principal_ids=principal_ids,
        ):
            raise ValueError("Authorized Jira issue was not found.")

        return AuthorizedJiraIssue(
            connector_id=connector.id,
            document_id=source_document.id,
            external_id=source_document.external_id,
            title=source_document.title,
            source_url=source_document.source_url,
            connector_config=dict(connector.config_json or {}),
            credential_auth_kind=credential.auth_kind,
            credential_env_ref=credential.env_ref,
            credential_value=getattr(credential, "value", None),
        )

    def _is_legacy_authorized(
        self,
        *,
        document_id: UUID,
        principal_ids: list[str] | tuple[str, ...],
    ) -> bool:
        if not principal_ids:
            return False
        allowed_principal_ids = self._load_legacy_allowed_principal_ids(document_id=document_id)
        if not allowed_principal_ids:
            return False
        return bool(set(principal_ids).intersection(allowed_principal_ids))

    def _load_legacy_allowed_principal_ids(self, *, document_id: UUID) -> tuple[str, ...]:
        rows = self.session.execute(
            select(DocumentChunk.allowed_principal_ids).where(DocumentChunk.document_id == document_id)
        ).all()
        principals: list[str] = []
        for row in rows:
            values = row[0] if isinstance(row, tuple) else row
            for value in values or ():
                if isinstance(value, str):
                    principals.append(value)
        return tuple(dict.fromkeys(principals))

    def _resolve_access_token_and_base_url(self, issue: AuthorizedJiraIssue) -> tuple[str, str]:
        base_url = _resolve_config_string(issue.connector_config.get("base_url"))
        if base_url is None:
            raise ValueError("Jira connector is missing base_url config.")

        if issue.credential_auth_kind == JIRA_REFRESH_TOKEN_CREDENTIAL_KIND:
            credential = self._load_latest_connector_credential(connector_id=issue.connector_id)
            if credential is None:
                raise ValueError("Jira connector is missing credential metadata.")
            token_bundle = refresh_jira_connector_credential(
                session=self.session,
                credential=credential,
            )
            access_token = token_bundle.access_token
            return access_token, build_jira_oauth_api_base_url(access_token=access_token, base_url=base_url)

        if issue.credential_value:
            return issue.credential_value, base_url
        if issue.credential_env_ref:
            return self.secret_resolver.resolve(issue.credential_env_ref), base_url
        raise ValueError("Jira connector is missing credential metadata.")


def _resolve_config_string(value: object) -> str | None:
    try:
        return resolve_string_value(value)
    except ConfigReferenceError:
        return None

def _format_issue_payload(payload: dict[str, object]) -> str:
    raw_fields = payload.get("fields")
    fields: dict[str, object] = cast(dict[str, object], raw_fields) if isinstance(raw_fields, dict) else {}
    issue_key = _read_string(payload.get("key")) or "unknown"
    summary = _read_string(fields.get("summary")) or issue_key
    status_name = _read_nested_string(fields, "status", "name")
    assignee = _read_nested_string(fields, "assignee", "displayName")
    description = _extract_jira_text(fields.get("description"))
    raw_labels = fields.get("labels")
    labels = [str(item).strip() for item in raw_labels if str(item).strip()] if isinstance(raw_labels, list) else []
    raw_comments_payload = fields.get("comment")
    comments_payload: dict[str, object] = (
        cast(dict[str, object], raw_comments_payload) if isinstance(raw_comments_payload, dict) else {}
    )
    raw_comments = comments_payload.get("comments")
    comments: list[object] = raw_comments if isinstance(raw_comments, list) else []
    raw_subtasks = fields.get("subtasks")
    subtasks: list[object] = raw_subtasks if isinstance(raw_subtasks, list) else []

    lines = [
        "Structured Jira evidence:",
        f"Issue key: {issue_key}",
        f"Summary: {summary}",
    ]
    if status_name:
        lines.append(f"Status: {status_name}")
    if assignee:
        lines.append(f"Assignee: {assignee}")
    if labels:
        lines.append(f"Labels: {', '.join(labels)}")
    if description:
        lines.extend(
            [
                "Description excerpt:",
                _truncate_text(description, max_characters=MAX_JIRA_DESCRIPTION_CHARACTERS),
            ]
        )
    if subtasks:
        lines.append(f"Subtasks (up to {MAX_JIRA_SUBTASK_COUNT}):")
        for subtask in subtasks[:MAX_JIRA_SUBTASK_COUNT]:
            if not isinstance(subtask, dict):
                continue
            subtask_key = _read_string(subtask.get("key"))
            raw_subtask_fields = subtask.get("fields")
            subtask_fields: dict[str, object] = (
                cast(dict[str, object], raw_subtask_fields) if isinstance(raw_subtask_fields, dict) else {}
            )
            subtask_summary = _read_string(subtask_fields.get("summary"))
            subtask_status = _read_nested_string(subtask_fields, "status", "name")
            subtask_line = " - ".join(
                value for value in [subtask_key, subtask_summary, subtask_status] if value
            )
            if subtask_line:
                lines.append(subtask_line)
    if comments:
        lines.append(f"Recent comments (up to {MAX_JIRA_COMMENT_COUNT}):")
        for comment in comments[:MAX_JIRA_COMMENT_COUNT]:
            if not isinstance(comment, dict):
                continue
            author = _read_nested_string(comment, "author", "displayName") or _read_nested_string(
                comment, "author", "emailAddress"
            )
            body = _truncate_text(_extract_jira_text(comment.get("body")), max_characters=MAX_JIRA_COMMENT_CHARACTERS)
            timestamp = _read_string(comment.get("updated")) or _read_string(comment.get("created"))
            label = " | ".join(part for part in [author, timestamp] if part)
            if label and body:
                lines.append(f"{label}: {body}")
            elif body:
                lines.append(body)
    return "\n".join(lines).strip()


def _truncate_text(value: str, *, max_characters: int) -> str:
    normalized = value.strip()
    if len(normalized) <= max_characters:
        return normalized
    return f"{normalized[: max_characters - 3].rstrip()}..."


def _read_nested_string(payload: object, *keys: str) -> str | None:
    current = payload
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return _read_string(current)


def _extract_jira_text(value: object) -> str:
    if isinstance(value, str):
        return value.strip()
    if not isinstance(value, dict):
        return ""
    collected: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, str):
            text = node.strip()
            if text:
                collected.append(text)
            return
        if isinstance(node, list):
            for item in node:
                walk(item)
            return
        if not isinstance(node, dict):
            return
        walk(node.get("text"))
        walk(node.get("content"))

    walk(value)
    return "\n".join(collected).strip()
