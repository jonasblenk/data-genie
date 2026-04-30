from __future__ import annotations

from datetime import UTC, datetime
from urllib.parse import quote

from fastapi import HTTPException

from app.db.models import Connector, ConnectorCredential
from app.config import get_settings
from data_genie_shared.config_refs import ConfigReferenceError, resolve_string_list_value
from data_genie_plugin_jira.api.helpers import jira_probe_get, resolve_jira_access_token_and_api_base_url


def probe_jira_acl_capabilities(
    *,
    service,
    connector: Connector,
    credential: ConnectorCredential,
    actor_email: str | None = None,
) -> dict[str, object]:
    if connector.connector_type != "jira":
        return {"mode": "unsupported", "last_checked_at": datetime.now(tz=UTC).isoformat()}

    try:
        access_token, api_base_url = resolve_jira_access_token_and_api_base_url(
            service=service,
            connector=connector,
            credential=credential,
        )
    except HTTPException:
        return {"mode": "unsupported", "last_checked_at": datetime.now(tz=UTC).isoformat()}

    try:
        project_keys = resolve_string_list_value(
            connector.config_json.get("project_keys") if isinstance(connector.config_json, dict) else None
        )
    except ConfigReferenceError as exc:
        raise HTTPException(status_code=400, detail="Jira connector is missing project_keys config.") from exc
    project_key = project_keys[0] if project_keys else None

    can_read_permission_schemes = jira_probe_get(
        api_base_url=api_base_url,
        access_token=access_token,
        path=None if project_key is None else f"/rest/api/3/project/{quote(project_key)}/permissionscheme",
        timeout_seconds=get_settings().worker_request_timeout_seconds,
    )
    can_read_issue_security_schemes = jira_probe_get(
        api_base_url=api_base_url,
        access_token=access_token,
        path=None if project_key is None else f"/rest/api/3/project/{quote(project_key)}/issuesecuritylevelscheme",
        accept_404=True,
        timeout_seconds=get_settings().worker_request_timeout_seconds,
    )
    can_read_project_roles = jira_probe_get(
        api_base_url=api_base_url,
        access_token=access_token,
        path=None if project_key is None else f"/rest/api/3/project/{quote(project_key)}/role",
        timeout_seconds=get_settings().worker_request_timeout_seconds,
    )
    can_read_groups = jira_probe_get(
        api_base_url=api_base_url,
        access_token=access_token,
        path="/rest/api/3/group/bulk?maxResults=1",
        accept_404=True,
        timeout_seconds=get_settings().worker_request_timeout_seconds,
    )
    can_map_actor_identities = jira_probe_get(
        api_base_url=api_base_url,
        access_token=access_token,
        path=f"/rest/api/3/user/search?query={quote((actor_email or 'data.genie.probe@example.com'))}",
        accept_404=True,
        timeout_seconds=get_settings().worker_request_timeout_seconds,
    )
    capability_values = [
        can_read_permission_schemes,
        can_read_issue_security_schemes,
        can_read_project_roles,
        can_read_groups,
        can_map_actor_identities,
    ]
    mode = "full" if all(capability_values) else "partial_fail_closed"
    if not any(capability_values):
        mode = "unsupported"
    return {
        "can_read_permission_schemes": can_read_permission_schemes,
        "can_read_issue_security_schemes": can_read_issue_security_schemes,
        "can_read_project_roles": can_read_project_roles,
        "can_read_groups": can_read_groups,
        "can_map_actor_identities": can_map_actor_identities,
        "mode": mode,
        "last_checked_at": datetime.now(tz=UTC).isoformat(),
    }
