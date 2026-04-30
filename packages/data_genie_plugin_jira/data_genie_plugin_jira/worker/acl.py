from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any, cast

from app.connectors.common import ConnectorRequestContext, decode_json_response, normalize_optional_string
from data_genie_shared.parsing import read_int as _read_int


def _ensure_int(value: int | None, *, default: int) -> int:
    return value if isinstance(value, int) else default

logger = logging.getLogger("data_genie.worker.fetchers")


def _normalize_identifier(value: object) -> str | None:
    if isinstance(value, str):
        normalized = value.strip()
        return normalized or None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value)
    return None


@dataclass(frozen=True, slots=True)
class JiraAclRequest:
    api_base_url: str
    access_token: str
    request_policy: Any


@dataclass(frozen=True, slots=True)
class JiraIssueAclResolution:
    allowed_principal_ids: tuple[str, ...]
    metadata: dict[str, Any]
    is_complete: bool
    unresolved_holder_types: tuple[str, ...]
    warnings: tuple[str, ...]


class JiraIssueAclResolver:
    def __init__(
        self,
        *,
        runtime: ConnectorRequestContext,
        api_base_url: str,
        access_token: str,
        request_policy: Any,
    ) -> None:
        self.runtime = runtime
        self.request = JiraAclRequest(
            api_base_url=api_base_url,
            access_token=access_token,
            request_policy=request_policy,
        )
        self._project_browse_holders: dict[str, tuple[dict[str, Any], ...]] = {}
        self._project_issue_security_scheme_ids: dict[str, str] = {}
        self._issue_security_holders: dict[tuple[str, str], tuple[dict[str, Any], ...]] = {}
        self._project_role_holders: dict[tuple[str, str], dict[str, Any]] = {}
        self._application_role_holders: dict[str, dict[str, Any]] = {}
        self._soft_unresolved_holder_types: set[str] = set()
        self._soft_warnings: list[str] = []

    def resolve_issue_acl(self, issue: dict[str, Any]) -> JiraIssueAclResolution:
        self._soft_unresolved_holder_types = set()
        self._soft_warnings = []
        fields = issue.get("fields") if isinstance(issue.get("fields"), dict) else {}
        project_key = _read_nested_string(fields, ("project", "key"))
        if not project_key:
            raise ValueError("Jira issue is missing project metadata required for ACL resolution.")

        browse_holders = self._load_project_browse_holders(project_key)
        serialized_browse_holders, browse_unresolved_holder_types, browse_warnings = self._resolve_holders(
            holders=browse_holders,
            project_key=project_key,
            issue=None,
            warning_event_name="jira_acl_browse_holder_unmapped",
            warning_context={"project_key": project_key},
        )
        security_level_id = _read_nested_string(fields, ("security", "id"))
        issue_security_holders: tuple[dict[str, Any], ...] = ()
        serialized_issue_security_holders: list[dict[str, Any]] = []
        issue_security_unresolved_holder_types: tuple[str, ...] = ()
        issue_security_warnings: tuple[str, ...] = ()
        if not security_level_id:
            allowed_principals: tuple[str, ...] = ()
        else:
            scheme_id = self._resolve_project_issue_security_scheme_id(project_key)
            issue_security_holders = self._resolve_issue_security_holders(
                scheme_id=scheme_id,
                security_level_id=security_level_id,
            )
            serialized_issue_security_holders, issue_security_unresolved_holder_types, issue_security_warnings = (
                self._resolve_holders(
                    holders=issue_security_holders,
                    project_key=project_key,
                    issue=issue,
                    warning_event_name="jira_acl_issue_security_holder_unmapped",
                    warning_context={
                        "project_key": project_key,
                        "security_level_id": security_level_id,
                    },
                )
            )
            allowed_principals = ()

        unresolved_holder_types = tuple(
            sorted(
                {
                    *browse_unresolved_holder_types,
                    *issue_security_unresolved_holder_types,
                    *self._soft_unresolved_holder_types,
                }
            )
        )
        warnings = tuple(dict.fromkeys([*browse_warnings, *issue_security_warnings, *self._soft_warnings]))
        reporter_account_id = _read_nested_string(fields, ("reporter", "accountId"))
        assignee_account_id = _read_nested_string(fields, ("assignee", "accountId"))
        metadata = {
            "version": 1,
            "project_key": project_key,
            "browse_holders": serialized_browse_holders,
            "issue_security_level_id": security_level_id,
            "issue_security_holders": serialized_issue_security_holders,
            "reporter_account_id": reporter_account_id,
            "assignee_account_id": assignee_account_id,
            "unresolved_holder_types": list(unresolved_holder_types),
            "is_complete": len(unresolved_holder_types) == 0,
            "mode": "full" if len(unresolved_holder_types) == 0 else "partial_fail_closed",
            "resolution_warnings": list(warnings),
        }
        return JiraIssueAclResolution(
            allowed_principal_ids=allowed_principals,
            metadata=metadata,
            is_complete=bool(metadata["is_complete"]),
            unresolved_holder_types=unresolved_holder_types,
            warnings=warnings,
        )

    def resolve_issue_allowed_principal_ids(self, issue: dict[str, Any]) -> list[str]:
        return list(self.resolve_issue_acl(issue).allowed_principal_ids)

    def _load_project_browse_holders(self, project_key: str) -> tuple[dict[str, Any], ...]:
        cached = self._project_browse_holders.get(project_key)
        if cached is not None:
            return cached

        scheme_payload = self._request_json(
            method="GET",
            url=f"{self.request.api_base_url}/rest/api/3/project/{project_key}/permissionscheme",
        )
        scheme_id = _normalize_identifier(scheme_payload.get("id"))
        if not scheme_id:
            raise ValueError(f"Jira project {project_key!r} is missing an assigned permission scheme.")

        grants_payload = self._request_json(
            method="GET",
            url=f"{self.request.api_base_url}/rest/api/3/permissionscheme/{scheme_id}/permission",
        )
        permissions = grants_payload.get("permissions")
        if not isinstance(permissions, list):
            raise ValueError(f"Jira permission scheme {scheme_id!r} returned an invalid permissions payload.")

        holders: list[dict[str, Any]] = []
        saw_browse_grant = False
        for permission in permissions:
            if not isinstance(permission, dict):
                continue
            if normalize_optional_string(permission.get("permission")) != "BROWSE_PROJECTS":
                continue
            holder = permission.get("holder") if isinstance(permission.get("holder"), dict) else None
            if holder is None:
                continue
            saw_browse_grant = True
            holders.append(holder)

        if not saw_browse_grant:
            raise ValueError(f"Jira project {project_key!r} has no Browse Projects grants to derive ACLs from.")
        resolved = tuple(holders)
        self._project_browse_holders[project_key] = resolved
        return resolved

    def _resolve_holders(
        self,
        *,
        holders: tuple[dict[str, Any], ...],
        project_key: str,
        issue: dict[str, Any] | None,
        warning_event_name: str,
        warning_context: dict[str, str],
    ) -> tuple[list[dict[str, Any]], tuple[str, ...], tuple[str, ...]]:
        serialized_holders: list[dict[str, Any]] = []
        unresolved_holder_types: set[str] = set()
        warnings: list[str] = []
        for holder in holders:
            try:
                serialized_holders.append(
                    self._resolve_holder_metadata(holder=holder, project_key=project_key, issue=issue)
                )
            except ValueError as exc:
                holder_type = normalize_optional_string(holder.get("type")) or "unknown"
                unresolved_holder_types.add(holder_type)
                warnings.append(str(exc))
                logger.warning(
                    "%s context=%s holder_type=%s error=%s",
                    warning_event_name,
                    ",".join(f"{key}={value}" for key, value in warning_context.items()),
                    holder_type,
                    exc,
                )
        return serialized_holders, tuple(sorted(unresolved_holder_types)), tuple(dict.fromkeys(warnings))

    def _resolve_project_issue_security_scheme_id(self, project_key: str) -> str:
        cached = self._project_issue_security_scheme_ids.get(project_key)
        if cached is not None:
            return cached

        scheme_payload = self._request_json(
            method="GET",
            url=f"{self.request.api_base_url}/rest/api/3/project/{project_key}/issuesecuritylevelscheme",
        )
        scheme_id = _normalize_identifier(scheme_payload.get("id"))
        if not scheme_id:
            raise ValueError(f"Jira project {project_key!r} is missing issue security scheme metadata.")
        self._project_issue_security_scheme_ids[project_key] = scheme_id
        return scheme_id

    def _resolve_issue_security_holders(self, *, scheme_id: str, security_level_id: str) -> tuple[dict[str, Any], ...]:
        cache_key = (scheme_id, security_level_id)
        cached = self._issue_security_holders.get(cache_key)
        if cached is not None:
            return cached

        start_at = 0
        holders: list[dict[str, Any]] = []
        while True:
            payload = self._request_json(
                method="GET",
                url=f"{self.request.api_base_url}/rest/api/3/issuesecurityschemes/{scheme_id}/members",
                query={
                    "issueSecurityLevelId": security_level_id,
                    "maxResults": 100,
                    "startAt": start_at,
                },
            )
            values = payload.get("values")
            if not isinstance(values, list):
                raise ValueError(
                    f"Jira issue security scheme {scheme_id!r} returned an invalid members payload for level {security_level_id!r}."
                )
            for value in values:
                if not isinstance(value, dict):
                    continue
                holder = value.get("holder") if isinstance(value.get("holder"), dict) else None
                if holder is not None:
                    holders.append(holder)
            if payload.get("isLast") is True:
                break
            page_size = _ensure_int(_read_int(payload.get("maxResults"), default=100), default=100)
            start_at += page_size
            if not values:
                break

        resolved = tuple(holders)
        self._issue_security_holders[cache_key] = resolved
        return resolved

    def _resolve_holder_metadata(
        self,
        *,
        holder: dict[str, Any],
        project_key: str,
        issue: dict[str, Any] | None,
    ) -> dict[str, Any]:
        holder_type = normalize_optional_string(holder.get("type"))
        if holder_type == "group":
            return self._serialize_group_holder(holder)
        if holder_type == "user":
            return self._serialize_user_holder(holder)
        if holder_type == "projectRole":
            role_id = normalize_optional_string(holder.get("value")) or normalize_optional_string(holder.get("parameter"))
            if not role_id:
                raise ValueError("Jira project role holder is missing a role identifier.")
            return self._serialize_project_role_holder(project_key=project_key, role_id=role_id)
        if holder_type == "applicationRole":
            role_key = normalize_optional_string(holder.get("value")) or normalize_optional_string(holder.get("parameter"))
            if not role_key:
                raise ValueError("Jira application role holder is missing a role identifier.")
            return self._serialize_application_role_holder(role_key)
        if holder_type == "assignee":
            if issue is None:
                raise ValueError("Jira ACL holder type 'assignee' requires issue context.")
            return {"type": "assignee"}
        if holder_type == "reporter":
            if issue is None:
                raise ValueError("Jira ACL holder type 'reporter' requires issue context.")
            return {"type": "reporter"}
        if holder_type in {"anyone", "groupCustomField", "projectLead", "sd.customer.portal.only", "userCustomField"}:
            raise ValueError(
                f"Jira ACL holder type {holder_type!r} cannot be mapped safely into Data Genie principals."
            )
        raise ValueError(f"Unsupported Jira ACL holder type: {holder_type!r}.")

    def _serialize_user_holder(self, holder: dict[str, Any]) -> dict[str, Any]:
        raw_holder_user = holder.get("user")
        holder_user: dict[str, Any] = cast(dict[str, Any], raw_holder_user) if isinstance(raw_holder_user, dict) else {}
        account_id = normalize_optional_string(holder_user.get("accountId"))
        if not account_id:
            account_id = normalize_optional_string(holder.get("value")) or normalize_optional_string(holder.get("parameter"))
        if not account_id:
            raise ValueError("Jira user holder is missing an account identifier.")
        serialized = _serialize_holder(holder)
        serialized["type"] = "user"
        serialized["account_id"] = account_id
        return serialized

    def _serialize_group_holder(self, holder: dict[str, Any]) -> dict[str, Any]:
        group_id = normalize_optional_string(holder.get("value"))
        group_name = normalize_optional_string(holder.get("parameter"))
        if not group_id and not group_name:
            raise ValueError("Jira group holder is missing both group ID and group name.")
        serialized = _serialize_holder(holder)
        serialized["type"] = "group"
        return serialized

    def _serialize_project_role_holder(self, *, project_key: str, role_id: str) -> dict[str, Any]:
        cache_key = (project_key, role_id)
        cached = self._project_role_holders.get(cache_key)
        if cached is not None:
            return cached

        payload = self._request_json(
            method="GET",
            url=f"{self.request.api_base_url}/rest/api/3/project/{project_key}/role/{role_id}",
        )
        actors = payload.get("actors")
        if not isinstance(actors, list):
            raise ValueError(f"Jira project role {role_id!r} in project {project_key!r} returned an invalid actors payload.")

        serialized: dict[str, Any] = {"type": "projectRole", "value": role_id}
        user_account_ids: set[str] = set()
        group_ids: set[str] = set()
        for actor in actors:
            if not isinstance(actor, dict):
                continue
            actor_user = actor.get("actorUser") if isinstance(actor.get("actorUser"), dict) else None
            actor_group = actor.get("actorGroup") if isinstance(actor.get("actorGroup"), dict) else None
            if actor_user is not None:
                account_id = normalize_optional_string(actor_user.get("accountId"))
                if account_id:
                    user_account_ids.add(account_id)
                else:
                    warning = f"Jira project role {role_id!r} in project {project_key!r} exposed a user actor without accountId."
                    self._soft_unresolved_holder_types.add("projectRole")
                    self._soft_warnings.append(warning)
                    logger.warning(
                        "jira_acl_project_role_actor_unmapped project_key=%s role_id=%s actor_type=user error=%s",
                        project_key,
                        role_id,
                        warning,
                    )
                continue
            if actor_group is not None:
                group_id = normalize_optional_string(actor_group.get("groupId"))
                if group_id:
                    group_ids.add(group_id)
                else:
                    warning = f"Jira project role {role_id!r} in project {project_key!r} exposed a group actor without groupId."
                    self._soft_unresolved_holder_types.add("projectRole")
                    self._soft_warnings.append(warning)
                    logger.warning(
                        "jira_acl_project_role_actor_unmapped project_key=%s role_id=%s actor_type=group error=%s",
                        project_key,
                        role_id,
                        warning,
                    )

        if user_account_ids:
            serialized["user_account_ids"] = sorted(user_account_ids)
        if group_ids:
            serialized["group_ids"] = sorted(group_ids)
        self._project_role_holders[cache_key] = serialized
        return serialized

    def _serialize_application_role_holder(self, role_key: str) -> dict[str, Any]:
        cached = self._application_role_holders.get(role_key)
        if cached is not None:
            return cached

        payload = self._request_json(
            method="GET",
            url=f"{self.request.api_base_url}/rest/api/3/applicationrole/{role_key}",
        )
        group_details = payload.get("groupDetails")
        if not isinstance(group_details, list):
            raise ValueError(f"Jira application role {role_key!r} returned an invalid groupDetails payload.")

        group_ids = tuple(
            sorted(
                {
                    group_id
                    for group_detail in group_details
                    if isinstance(group_detail, dict)
                    for group_id in [normalize_optional_string(group_detail.get("groupId"))]
                    if group_id
                }
            )
        )
        if not group_ids:
            raise ValueError(f"Jira application role {role_key!r} did not expose any groups to expand.")
        serialized = {
            "type": "applicationRole",
            "value": role_key,
            "group_ids": list(group_ids),
        }
        self._application_role_holders[role_key] = serialized
        return serialized

    def _request_json(
        self,
        *,
        method: str,
        url: str,
        query: dict[str, object] | None = None,
    ) -> dict[str, Any]:
        outcome = self.runtime.request_with_retries(
            method=method,
            url=url,
            headers={
                "Authorization": f"Bearer {self.request.access_token}",
                "Accept": "application/json",
            },
            query=query,
            request_policy=self.request.request_policy,
        )
        try:
            return decode_json_response(outcome.response)
        except ValueError as exc:
            logger.warning("jira_acl_request_failed method=%s url=%s error=%s", method, url, exc)
            raise


def _read_nested_string(value: object, path: tuple[str, ...]) -> str | None:
    current = value
    for part in path:
        if not isinstance(current, dict):
            return None
        current = current.get(part)
    return normalize_optional_string(current)


def _serialize_holder(holder: dict[str, Any]) -> dict[str, Any]:
    serialized: dict[str, Any] = {}
    holder_type = normalize_optional_string(holder.get("type"))
    if holder_type:
        serialized["type"] = holder_type
    value = normalize_optional_string(holder.get("value"))
    if value:
        serialized["value"] = value
    parameter = normalize_optional_string(holder.get("parameter"))
    if parameter:
        serialized["parameter"] = parameter
    user = holder.get("user") if isinstance(holder.get("user"), dict) else None
    if user is not None:
        account_id = normalize_optional_string(user.get("accountId"))
        email_address = normalize_optional_string(user.get("emailAddress"))
        if account_id:
            serialized["account_id"] = account_id
        if email_address:
            serialized["email_address"] = email_address
    return serialized
