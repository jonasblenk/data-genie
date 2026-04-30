from __future__ import annotations

from dataclasses import dataclass, field
import json
from socket import timeout as SocketTimeout
from typing import Any
from uuid import UUID
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from data_genie_shared.config_refs import ConfigReferenceError, resolve_string_value
from data_genie_shared.parsing import read_string as _read_string
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from data_genie_plugin_jira.api.oauth import JIRA_REFRESH_TOKEN_CREDENTIAL_KIND, build_jira_oauth_api_base_url
from data_genie_plugin_jira.api.oauth_credentials import refresh_jira_connector_credential
from app.db.models import (
    Connector,
    ConnectorActorIdentity,
    ConnectorActorIdentityKind,
    ConnectorActorPrincipal,
    ConnectorActorPrincipalKind,
    ConnectorCredential,
)


@dataclass(frozen=True, slots=True)
class JiraActorAclIdentity:
    account_id: str
    group_ids: frozenset[str]
    application_role_ids: frozenset[str]
    project_role_ids: frozenset[str]


@dataclass(frozen=True, slots=True)
class JiraAclDecision:
    mode: str
    allowed: bool
    reason_code: str


@dataclass(slots=True)
class JiraAclAuthorizer:
    session: Session
    _identity_cache: dict[tuple[UUID, UUID], JiraActorAclIdentity | None] = field(default_factory=dict, init=False)

    def _get_connector_actor_identity(
        self,
        *,
        connector_id: UUID,
        user_id: UUID,
    ) -> ConnectorActorIdentity | None:
        return self.session.execute(
            select(ConnectorActorIdentity)
            .where(
                ConnectorActorIdentity.connector_id == connector_id,
                ConnectorActorIdentity.user_id == user_id,
                ConnectorActorIdentity.identity_kind == ConnectorActorIdentityKind.JIRA_ACCOUNT,
            )
            .order_by(
                ConnectorActorIdentity.last_verified_at.desc().nullslast(),
                ConnectorActorIdentity.updated_at.desc(),
                ConnectorActorIdentity.created_at.desc(),
            )
            .limit(1)
        ).scalar_one_or_none()

    def evaluate(
        self,
        *,
        connector_id: UUID,
        user_id: UUID | None,
        user_email: str | None = None,
        document_metadata: dict[str, Any] | None,
        chunk_metadata: dict[str, Any] | None,
    ) -> JiraAclDecision:
        return self._evaluate_native(
            connector_id=connector_id,
            user_id=user_id,
            user_email=user_email,
            document_metadata=document_metadata,
            chunk_metadata=chunk_metadata,
        )

    def is_authorized(
        self,
        *,
        connector_id: UUID,
        user_id: UUID | None,
        user_email: str | None = None,
        document_metadata: dict[str, Any] | None,
        chunk_metadata: dict[str, Any] | None,
    ) -> bool:
        return self.evaluate(
            connector_id=connector_id,
            user_id=user_id,
            user_email=user_email,
            document_metadata=document_metadata,
            chunk_metadata=chunk_metadata,
        ).allowed

    def _evaluate_native(
        self,
        *,
        connector_id: UUID,
        user_id: UUID | None,
        user_email: str | None,
        document_metadata: dict[str, Any] | None,
        chunk_metadata: dict[str, Any] | None,
    ) -> JiraAclDecision:
        if user_id is None:
            return JiraAclDecision(mode="enforced", allowed=False, reason_code="missing_user_id")

        jira_acl = self._read_jira_acl(chunk_metadata) or self._read_jira_acl(document_metadata)
        if jira_acl is None:
            return JiraAclDecision(mode="enforced", allowed=False, reason_code="missing_jira_acl_metadata")
        if jira_acl.get("is_complete") is not True:
            return JiraAclDecision(mode="enforced", allowed=False, reason_code="incomplete_jira_acl")

        identity = self._load_identity(connector_id=connector_id, user_id=user_id, user_email=user_email)
        if identity is None:
            return JiraAclDecision(mode="enforced", allowed=False, reason_code="missing_identity_mapping")

        browse_holders = jira_acl.get("browse_holders")
        if not isinstance(browse_holders, list):
            return JiraAclDecision(mode="enforced", allowed=False, reason_code="missing_browse_holders")
        browse_reason = self._first_holder_denial_reason(holders=browse_holders, identity=identity)
        if not self._holders_grant_access(holders=browse_holders, jira_acl=jira_acl, identity=identity):
            return JiraAclDecision(mode="enforced", allowed=False, reason_code=browse_reason)

        issue_security_level_id = _read_string(jira_acl.get("issue_security_level_id"))
        if issue_security_level_id is None:
            return JiraAclDecision(mode="enforced", allowed=True, reason_code="allowed_native_acl")

        issue_security_holders = jira_acl.get("issue_security_holders")
        if not isinstance(issue_security_holders, list):
            return JiraAclDecision(mode="enforced", allowed=False, reason_code="missing_issue_security_holders")
        issue_security_reason = self._first_holder_denial_reason(holders=issue_security_holders, identity=identity)
        allowed = self._holders_grant_access(holders=issue_security_holders, jira_acl=jira_acl, identity=identity)
        return JiraAclDecision(mode="enforced", allowed=allowed, reason_code="allowed_native_acl" if allowed else issue_security_reason)

    def _load_identity(self, *, connector_id: UUID, user_id: UUID, user_email: str | None) -> JiraActorAclIdentity | None:
        cache_key = (connector_id, user_id)
        cached = self._identity_cache.get(cache_key)
        if cache_key in self._identity_cache:
            return cached

        identity = self._get_connector_actor_identity(connector_id=connector_id, user_id=user_id)
        if identity is None:
            identity = self._sync_identity_from_email(connector_id=connector_id, user_id=user_id, user_email=user_email)
            if identity is None:
                self._identity_cache[cache_key] = None
                return None

        principals = self.session.execute(
            select(ConnectorActorPrincipal).where(
                ConnectorActorPrincipal.connector_actor_identity_id == identity.id,
            )
        ).scalars().all()
        resolved = JiraActorAclIdentity(
            account_id=identity.external_user_id,
            group_ids=frozenset(
                principal.external_principal_id
                for principal in principals
                if principal.principal_kind == ConnectorActorPrincipalKind.JIRA_GROUP
            ),
            application_role_ids=frozenset(
                principal.external_principal_id
                for principal in principals
                if principal.principal_kind == ConnectorActorPrincipalKind.JIRA_APPLICATION_ROLE
            ),
            project_role_ids=frozenset(
                principal.external_principal_id
                for principal in principals
                if principal.principal_kind == ConnectorActorPrincipalKind.JIRA_PROJECT_ROLE
            ),
        )
        self._identity_cache[cache_key] = resolved
        return resolved

    def _holders_grant_access(
        self,
        *,
        holders: list[object],
        jira_acl: dict[str, Any],
        identity: JiraActorAclIdentity,
    ) -> bool:
        for holder in holders:
            if not isinstance(holder, dict):
                continue
            if self._holder_grants_access(holder=holder, jira_acl=jira_acl, identity=identity):
                return True
        return False

    def _holder_grants_access(
        self,
        *,
        holder: dict[str, Any],
        jira_acl: dict[str, Any],
        identity: JiraActorAclIdentity,
    ) -> bool:
        holder_type = _read_string(holder.get("type"))
        if holder_type == "group":
            group_id = _read_string(holder.get("value"))
            return group_id is not None and group_id in identity.group_ids
        if holder_type == "user":
            account_id = _read_string(holder.get("account_id")) or _read_string(holder.get("value"))
            return account_id is not None and account_id == identity.account_id
        if holder_type == "assignee":
            return _read_string(jira_acl.get("assignee_account_id")) == identity.account_id
        if holder_type == "reporter":
            return _read_string(jira_acl.get("reporter_account_id")) == identity.account_id
        if holder_type == "applicationRole":
            group_ids = _read_string_set(holder.get("group_ids"))
            if group_ids:
                return bool(identity.group_ids.intersection(group_ids))
            role_id = _read_string(holder.get("value"))
            return role_id is not None and role_id in identity.application_role_ids
        if holder_type == "projectRole":
            user_account_ids = _read_string_set(holder.get("user_account_ids"))
            if user_account_ids and identity.account_id in user_account_ids:
                return True
            group_ids = _read_string_set(holder.get("group_ids"))
            if group_ids and identity.group_ids.intersection(group_ids):
                return True
            role_id = _read_string(holder.get("value"))
            return role_id is not None and role_id in identity.project_role_ids
        if holder_type == "authenticated":
            return True
        return False

    def _first_holder_denial_reason(
        self,
        *,
        holders: list[object],
        identity: JiraActorAclIdentity,
    ) -> str:
        del identity
        if not holders:
            return "jira_acl_denied"
        return "jira_acl_denied"

    def _sync_identity_from_email(
        self,
        *,
        connector_id: UUID,
        user_id: UUID,
        user_email: str | None,
    ) -> ConnectorActorIdentity | None:
        if user_email is None:
            return None
        connector = self.session.get(Connector, connector_id)
        if connector is None:
            return None
        jira_user = self._find_jira_user_by_email(connector=connector, user_email=user_email)
        if jira_user is None:
            return None

        account_id = _read_string(jira_user.get("accountId"))
        if account_id is None:
            return None

        identity = ConnectorActorIdentity(
            connector_id=connector_id,
            user_id=user_id,
            identity_kind=ConnectorActorIdentityKind.JIRA_ACCOUNT,
            external_user_id=account_id,
            external_email=_read_string(jira_user.get("emailAddress")),
            display_name=_read_string(jira_user.get("displayName")),
        )
        self.session.add(identity)
        self.session.flush()

        group_principals = self._list_jira_user_groups(
            connector=connector,
            account_id=account_id,
        )
        self.session.execute(
            delete(ConnectorActorPrincipal).where(
                ConnectorActorPrincipal.connector_actor_identity_id == identity.id,
            )
        )
        self.session.add_all(
            [
                ConnectorActorPrincipal(
                    connector_actor_identity_id=identity.id,
                    principal_kind=ConnectorActorPrincipalKind.JIRA_GROUP,
                    external_principal_id=group_id,
                )
                for group_id in group_principals
            ]
        )
        self.session.commit()
        return identity

    def _resolve_access_token_and_api_base_url(
        self,
        *,
        connector: Connector,
        credential: ConnectorCredential,
    ) -> tuple[str, str]:
        try:
            base_url = resolve_string_value(connector.config_json.get("base_url"))
        except ConfigReferenceError as exc:
            raise ValueError("Jira connector base_url config is invalid.") from exc
        if base_url is None:
            raise ValueError("Jira connector base_url config is required.")
        if credential.auth_kind == JIRA_REFRESH_TOKEN_CREDENTIAL_KIND:
            token_bundle = refresh_jira_connector_credential(session=self.session, credential=credential)
            access_token = token_bundle.access_token
            return access_token, build_jira_oauth_api_base_url(access_token=access_token, base_url=base_url)
        access_token = credential.value or resolve_string_value(credential.env_ref, allow_none=False)
        if access_token is None:
            raise ValueError("Jira connector credential is missing an access token.")
        return access_token, base_url.rstrip("/")

    def _find_jira_user_by_email(
        self,
        *,
        connector: Connector,
        user_email: str,
    ) -> dict[str, Any] | None:
        credential = self._load_connector_credential(connector.id)
        if credential is None:
            return None
        access_token, api_base_url = self._resolve_access_token_and_api_base_url(connector=connector, credential=credential)
        response_body = _request_json(
            url=f"{api_base_url}/rest/api/3/user/search/query",
            access_token=access_token,
            query={"query": user_email, "maxResults": 1},
        )
        if not isinstance(response_body, list) or not response_body:
            return None
        user = response_body[0]
        return user if isinstance(user, dict) else None

    def _list_jira_user_groups(
        self,
        *,
        connector: Connector,
        account_id: str,
    ) -> set[str]:
        credential = self._load_connector_credential(connector.id)
        if credential is None:
            return set()
        access_token, api_base_url = self._resolve_access_token_and_api_base_url(connector=connector, credential=credential)
        response_body = _request_json(
            url=f"{api_base_url}/rest/api/3/user/groups",
            access_token=access_token,
            query={"accountId": account_id},
        )
        if not isinstance(response_body, list):
            return set()
        group_ids: set[str] = set()
        for item in response_body:
            if not isinstance(item, dict):
                continue
            group_id = _read_string(item.get("groupId"))
            if group_id is not None:
                group_ids.add(group_id)
        return group_ids

    def _load_connector_credential(self, connector_id: UUID) -> ConnectorCredential | None:
        return self.session.execute(
            select(ConnectorCredential)
            .where(ConnectorCredential.connector_id == connector_id)
            .order_by(ConnectorCredential.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()

    @staticmethod
    def _read_jira_acl(metadata: dict[str, Any] | None) -> dict[str, Any] | None:
        if metadata is None:
            return None
        jira_acl = metadata.get("jira_acl")
        if isinstance(jira_acl, dict):
            return jira_acl
        return None


def _request_json(
    *,
    url: str,
    access_token: str,
    query: dict[str, object] | None = None,
) -> Any:
    if query:
        from urllib.parse import urlencode

        url = f"{url}?{urlencode({key: value for key, value in query.items() if value is not None}, doseq=True)}"
    request = Request(
        url=url,
        method="GET",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        },
    )
    timeout_seconds = 30.0
    try:
        with urlopen(request, timeout=timeout_seconds) as response:
            body = response.read()
    except HTTPError as exc:
        body = exc.read()
        raise RuntimeError(f"jira_acl_request_failed status={exc.code} body={body!r}") from exc
    except (URLError, SocketTimeout) as exc:
        raise RuntimeError(f"jira_acl_request_failed error={exc}") from exc

    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("jira_acl_invalid_response") from exc


def _read_string_set(value: object) -> frozenset[str]:
    if not isinstance(value, list):
        return frozenset()
    return frozenset(
        normalized
        for item in value
        if isinstance(item, str)
        for normalized in [item.strip()]
        if normalized
    )
