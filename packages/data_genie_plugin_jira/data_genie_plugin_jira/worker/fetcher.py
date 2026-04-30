from __future__ import annotations

from dataclasses import dataclass
import json
import logging
from typing import Any, cast


from data_genie_plugin_jira.worker.acl import JiraIssueAclResolver
from data_genie_plugin_jira.worker.oauth import JIRA_REFRESH_TOKEN_CREDENTIAL_KIND, build_jira_oauth_api_base_url
from app.connectors.common import (
    ConnectorRequestContext,
    FetchBatchHandler,
    FetchProgressHandler,
    FetchResult,
    max_cursor,
    normalize_optional_string,
    parse_iso8601_datetime,
    read_nested_string,
    read_non_negative_int,
    read_positive_int,
    read_string_list_config,
    require_string_config,
    require_string_list_config,
    utcnow,
    decode_json_response,
)
from app.repository import ConnectorRecord

logger = logging.getLogger("data_genie.worker.fetchers")


@dataclass(frozen=True, slots=True)
class JiraCursorState:
    updated_after: str | None
    last_issue_id: str | None
    last_issue_key: str | None
    project_keys: tuple[str, ...]
    last_reconciled_at: str | None


class JiraConnectorFetcher:
    def __init__(self, runtime: ConnectorRequestContext) -> None:
        self.runtime = runtime

    def fetch(
        self,
        connector: ConnectorRecord,
        *,
        cursor_token: str | None,
        cursor_state: dict[str, object] | None,
        batch_handler: FetchBatchHandler | None = None,
        progress_handler: FetchProgressHandler | None = None,
    ) -> FetchResult:
        base_url = require_string_config(connector, "base_url").rstrip("/")
        project_keys = require_string_list_config(connector, "project_keys")
        access_token = self.runtime.resolve_access_token(connector)
        api_base_url = (
            build_jira_oauth_api_base_url(access_token=access_token, base_url=base_url)
            if connector.credential_auth_kind == JIRA_REFRESH_TOKEN_CREDENTIAL_KIND
            else base_url
        )
        page_size = read_positive_int(connector.config_json.get("page_size"), default=50)
        deletion_reconcile_interval_hours = read_positive_int(
            connector.config_json.get("deletion_reconcile_interval_hours"),
            default=24,
        )
        request_policy = self.runtime.build_request_policy(connector)
        acl_resolver = JiraIssueAclResolver(
            runtime=self.runtime,
            api_base_url=api_base_url,
            access_token=access_token,
            request_policy=request_policy,
        )
        logger.info(
            "jira_fetch_started connector_id=%s connector_name=%s base_url=%s project_keys=%s manual_cursor=%s",
            connector.id,
            connector.name,
            base_url,
            ",".join(project_keys),
            cursor_token is not None,
        )
        jira_cursor_state = read_jira_cursor_state(cursor_token=cursor_token, cursor_state=cursor_state)
        is_manual_cursor = cursor_token is not None
        reconcile_reason = None if is_manual_cursor else determine_jira_reconcile_reason(
            jira_cursor_state,
            project_keys=project_keys,
            deletion_reconcile_interval_hours=deletion_reconcile_interval_hours,
        )
        should_reconcile_deletions = reconcile_reason is not None

        jql_clauses = [f"project in ({', '.join(project_keys)})"]
        if jira_cursor_state.updated_after and jira_cursor_state.last_issue_id and not should_reconcile_deletions:
            jql_clauses.append(
                f'((updated > "{jira_cursor_state.updated_after}") '
                f'OR (updated = "{jira_cursor_state.updated_after}" AND id > {jira_cursor_state.last_issue_id}))'
            )
        elif jira_cursor_state.updated_after and not should_reconcile_deletions:
            jql_clauses.append(f'updated >= "{jira_cursor_state.updated_after}"')

        search_jql = f"{' AND '.join(jql_clauses)} ORDER BY updated ASC, id ASC"

        next_cursor = jira_cursor_state.updated_after
        next_issue_id = jira_cursor_state.last_issue_id
        next_issue_key = jira_cursor_state.last_issue_key
        is_incremental = jira_cursor_state.updated_after is not None and not should_reconcile_deletions
        normalized_payloads: list[dict[str, Any]] = []
        raw_documents: dict[str, dict[str, Any]] = {}
        accepted_document_count = 0
        page_count = 0
        total_available = 0
        next_page_token: str | None = None
        request_retry_count = 0
        rate_limit_retry_count = 0
        request_backoff_seconds = 0.0
        acl_mode = "full"
        unresolved_holder_types: set[str] = set()
        acl_resolution_warning_count = 0

        while True:
            if progress_handler is not None:
                progress_handler(
                    {
                        "phase": "fetching",
                        "message": f"Fetching Jira page {page_count + 1}",
                        "page_count": page_count,
                        "accepted_document_count": accepted_document_count,
                    }
                )
            request_body: dict[str, Any] = {
                "jql": search_jql,
                "fields": [
                    "summary",
                    "description",
                    "comment",
                    "labels",
                    "status",
                    "issuetype",
                    "project",
                    "updated",
                    "reporter",
                    "assignee",
                    "security",
                ],
                "maxResults": page_size,
            }
            if next_page_token:
                request_body["nextPageToken"] = next_page_token

            outcome = self.runtime.request_with_retries(
                method="POST",
                url=f"{api_base_url}/rest/api/3/search/jql",
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                },
                query=None,
                body=json.dumps(request_body).encode("utf-8"),
                request_policy=request_policy,
            )
            payload = decode_json_response(outcome.response)
            issues = payload.get("issues") or []
            if not isinstance(issues, list):
                raise ValueError("Jira search response must include an issues list.")

            page_count += 1
            request_retry_count += outcome.retry_count
            rate_limit_retry_count += outcome.rate_limit_retry_count
            request_backoff_seconds += outcome.backoff_seconds
            total_available = read_non_negative_int(payload.get("total"), default=total_available)
            page_normalized_payloads: list[dict[str, Any]] = []
            page_raw_documents: dict[str, dict[str, Any]] = {}

            for issue in issues:
                if not isinstance(issue, dict):
                    continue
                issue_id = normalize_optional_string(issue.get("id"))
                issue_key = str(issue.get("key") or "").strip()
                if not issue_key or not issue_id:
                    continue

                raw_fields = issue.get("fields")
                fields: dict[str, Any] = cast(dict[str, Any], raw_fields) if isinstance(raw_fields, dict) else {}
                updated_at = normalize_optional_string(fields.get("updated"))
                description = extract_jira_rich_text(fields.get("description"))
                raw_comments_payload = fields.get("comment")
                comments_payload: dict[str, Any] = (
                    cast(dict[str, Any], raw_comments_payload) if isinstance(raw_comments_payload, dict) else {}
                )
                comments = []
                for comment in comments_payload.get("comments") or []:
                    if not isinstance(comment, dict):
                        continue
                    raw_author = comment.get("author")
                    author: dict[str, Any] = cast(dict[str, Any], raw_author) if isinstance(raw_author, dict) else {}
                    comments.append(
                        {
                            "author": normalize_optional_string(author.get("displayName"))
                            or normalize_optional_string(author.get("emailAddress"))
                            or "Unknown",
                            "body": extract_jira_rich_text(comment.get("body")),
                        }
                    )

                acl_resolution = acl_resolver.resolve_issue_acl(issue)
                if acl_resolution.is_complete is False:
                    acl_mode = "partial_fail_closed"
                unresolved_holder_types.update(acl_resolution.unresolved_holder_types)
                acl_resolution_warning_count += len(acl_resolution.warnings)

                normalized_payload = {
                    "key": issue_key,
                    "summary": fields.get("summary") or issue_key,
                    "description": description,
                    "comments": comments,
                    "labels": fields.get("labels") or [],
                    "project_key": read_nested_string(fields, ("project", "key")),
                    "issue_type": read_nested_string(fields, ("issuetype", "name")),
                    "status": read_nested_string(fields, ("status", "name")),
                    "source_url": f"{base_url}/browse/{issue_key}",
                    "updated_at": updated_at,
                    "allowed_principal_ids": list(acl_resolution.allowed_principal_ids),
                    "jira_acl": acl_resolution.metadata,
                }
                page_normalized_payloads.append(normalized_payload)
                page_raw_documents[f"jira:{issue_key}"] = issue
                next_cursor = max_cursor(next_cursor, updated_at)
                next_issue_id = issue_id
                next_issue_key = issue_key

            if batch_handler is None:
                normalized_payloads.extend(page_normalized_payloads)
                raw_documents.update(page_raw_documents)
            elif page_normalized_payloads:
                batch_handler(tuple(page_normalized_payloads), page_raw_documents)
            accepted_document_count += len(page_normalized_payloads)

            fetched_count = len(issues)
            if fetched_count == 0:
                break
            total_available = read_non_negative_int(payload.get("total"), default=total_available)
            next_page_token = normalize_optional_string(payload.get("nextPageToken"))
            if payload.get("isLast") is True:
                break
            if not next_page_token:
                break

        next_cursor_state = {
            "kind": "jira.issue_search_cursor",
            "updated_after": next_cursor,
            "last_issue_id": next_issue_id,
            "last_issue_key": next_issue_key,
            "project_keys": project_keys,
            "cursor_strategy": "updated_then_issue_id",
            "deletion_strategy": "periodic_full_reconcile",
            "deletion_reconcile_interval_hours": deletion_reconcile_interval_hours,
            "last_reconciled_at": (
                utcnow().isoformat()
                if should_reconcile_deletions or not is_incremental
                else jira_cursor_state.last_reconciled_at
            ),
        }

        return FetchResult(
            connector_type="jira",
            payloads=tuple(normalized_payloads) if batch_handler is None else (),
            raw_documents=raw_documents if batch_handler is None else {},
            next_cursor=next_cursor,
            next_cursor_state=next_cursor_state,
            is_complete_snapshot=not is_incremental,
            stats={
                "fetched_count": accepted_document_count,
                "cursor_source": "jira_issue_search",
                "cursor_strategy": "updated_then_issue_id",
                "deletion_strategy": "periodic_full_reconcile",
                "deletion_reconciled": should_reconcile_deletions or not is_incremental,
                "deletion_reconcile_reason": reconcile_reason,
                "page_count": page_count,
                "total_available": total_available,
                "jira_acl_mode": acl_mode,
                "jira_acl_unresolved_holder_count": len(unresolved_holder_types),
                "jira_acl_unresolved_holder_types": sorted(unresolved_holder_types),
                "jira_acl_resolution_warning_count": acl_resolution_warning_count,
                "request_retry_count": request_retry_count,
                "rate_limit_retry_count": rate_limit_retry_count,
                "request_backoff_seconds": round(request_backoff_seconds, 3),
            },
        )


def extract_jira_rich_text(value: object) -> str:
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
        if not isinstance(node, dict):
            return
        if isinstance(node.get("text"), str):
            text = node["text"].strip()
            if text:
                collected.append(text)
        content = node.get("content")
        if isinstance(content, list):
            for child in content:
                walk(child)

    walk(value)
    return "\n".join(collected).strip()


def read_jira_cursor_state(
    *,
    cursor_token: str | None,
    cursor_state: dict[str, object] | None,
) -> JiraCursorState:
    if cursor_token:
        return JiraCursorState(
            updated_after=cursor_token,
            last_issue_id=None,
            last_issue_key=None,
            project_keys=(),
            last_reconciled_at=None,
        )
    if not isinstance(cursor_state, dict):
        return JiraCursorState(None, None, None, (), None)

    kind = normalize_optional_string(cursor_state.get("kind"))
    if kind == "jira.issue_search_cursor":
        return JiraCursorState(
            updated_after=normalize_optional_string(cursor_state.get("updated_after")),
            last_issue_id=normalize_optional_string(cursor_state.get("last_issue_id")),
            last_issue_key=normalize_optional_string(cursor_state.get("last_issue_key")),
            project_keys=tuple(read_string_list_config(cursor_state.get("project_keys"))),
            last_reconciled_at=normalize_optional_string(cursor_state.get("last_reconciled_at")),
        )
    if kind == "jira.updated_at":
        return JiraCursorState(
            updated_after=normalize_optional_string(cursor_state.get("updated_after")),
            last_issue_id=None,
            last_issue_key=None,
            project_keys=(),
            last_reconciled_at=None,
        )
    return JiraCursorState(None, None, None, (), None)


def determine_jira_reconcile_reason(
    cursor_state: JiraCursorState,
    *,
    project_keys: list[str],
    deletion_reconcile_interval_hours: int,
) -> str | None:
    if cursor_state.updated_after is None:
        return "missing_cursor"
    if cursor_state.project_keys and tuple(project_keys) != cursor_state.project_keys:
        return "project_scope_changed"
    last_reconciled_at = parse_iso8601_datetime(cursor_state.last_reconciled_at)
    if last_reconciled_at is None:
        return "missing_reconcile_timestamp"
    elapsed_seconds = (utcnow() - last_reconciled_at).total_seconds()
    if elapsed_seconds >= deletion_reconcile_interval_hours * 3600:
        return "interval_elapsed"
    return None
