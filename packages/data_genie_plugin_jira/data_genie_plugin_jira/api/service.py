from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import delete, select

from app.approvals.transport import UrlLibHttpTransport
from data_genie_plugin_base import CurrentActor
from app.auth.service import ensure_actor_persisted
from app.config import get_settings
from app.db.models import ConnectorCredential
from data_genie_plugin_base import ConnectorType
from data_genie_plugin_base.api_runtime.base import ApplicationPluginDefaultsMixin
from data_genie_plugin_base.api_runtime.types import PluginRetrievalAuthorizationResult
from data_genie_plugin_jira.api.capabilities import probe_jira_acl_capabilities
from data_genie_plugin_jira.api.config import validate_jira_connector_config
from data_genie_plugin_jira.api.metadata import JIRA_PLUGIN_METADATA, JIRA_TOOL_DEFINITIONS
from data_genie_plugin_jira.api.oauth import (
    JIRA_OAUTH_SCOPES,
    JIRA_REFRESH_TOKEN_CREDENTIAL_KIND,
    build_jira_oauth_authorization_url,
    exchange_jira_authorization_code,
    resolve_jira_oauth_resource,
    verify_jira_oauth_state,
)
from data_genie_plugin_jira.api.tools import JiraIssueReadTool, JiraSearchTool, JiraWriteActionTool
from data_genie_shared.parsing import read_int as _read_int, read_string as _read_string, read_string_list as _read_string_list
from data_genie_plugin_jira.api.approval import (
    JiraApprovalExecutor,
    build_jira_approval_connector_record,
    validate_jira_approval_request_payload,
)
from data_genie_plugin_jira.api.helpers import (
    find_jira_user_by_email,
    get_jira_current_user,
    is_workspace_jira_connector_ready,
    list_jira_user_groups,
    resolve_jira_access_token_and_api_base_url,
    serialize_user_plugin_connection,
    upsert_jira_actor_identity_from_user_profile,
)
from app.db.models import (
    AuditActorType,
    AuditEvent,
    Connector,
    ConnectorUserOAuthCredential,
    ConnectorActorIdentity,
    ConnectorActorIdentityKind,
    ConnectorActorPrincipal,
    ConnectorActorPrincipalKind,
)


class JiraPlugin(ApplicationPluginDefaultsMixin):
    metadata = JIRA_PLUGIN_METADATA

    @property
    def connector_type(self) -> ConnectorType:
        return self.metadata.connector_type

    @property
    def plugin_id(self) -> str:
        return self.metadata.plugin_id

    def validate_config(self, config_json: dict[str, object]) -> None:
        validate_jira_connector_config(config_json)

    def after_credential_upsert(self, *, service, connector, credential: ConnectorCredential | None, actor_email: str | None = None) -> None:
        if credential is None:
            return
        connector.config_json = {
            **dict(connector.config_json or {}),
            "jira_acl_capabilities": probe_jira_acl_capabilities(
                service=service,
                connector=connector,
                credential=credential,
                actor_email=actor_email,
            ),
        }

    def start_admin_auth(self, *, service, connector_id: UUID, redirect_uri: str, actor: CurrentActor, request_id: str) -> dict[str, str]:
        connector = service._get_connector_model(connector_id)
        if connector.connector_type != "jira":
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only Jira connectors support OAuth.")

        settings = get_settings()
        authorization_url, state = build_jira_oauth_authorization_url(
            settings=settings,
            connector_id=str(connector.id),
            redirect_uri=redirect_uri,
        )
        service.session.add(
            AuditEvent(
                event_name="connector.oauth_started",
                actor_type=AuditActorType.USER,
                actor_id=actor.email,
                request_id=request_id,
                target_type="connector",
                target_id=str(connector.id),
                metadata_json={"provider": "jira", "redirect_uri": redirect_uri},
            )
        )
        service.session.commit()
        return {"authorization_url": authorization_url, "state": state}

    def complete_admin_auth(
        self,
        *,
        service,
        connector_id: UUID,
        code: str,
        state: str,
        redirect_uri: str,
        actor: CurrentActor,
        request_id: str,
        ) -> dict[str, object]:
        connector = service._get_connector_model(connector_id)
        if connector.connector_type != "jira":
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only Jira connectors support OAuth.")

        settings = get_settings()
        verify_jira_oauth_state(
            settings=settings,
            state=state,
            connector_id=str(connector.id),
            redirect_uri=redirect_uri,
        )
        token_bundle = exchange_jira_authorization_code(
            settings=settings,
            code=code,
            redirect_uri=redirect_uri,
        )

        actor = ensure_actor_persisted(service.session, actor)
        credential = service._get_connector_credential_model(connector.id)
        credential_action = "created" if credential is None else "rotated"
        if credential is None:
            credential = ConnectorCredential(
                connector_id=connector.id,
                auth_kind=JIRA_REFRESH_TOKEN_CREDENTIAL_KIND,
                env_ref=None,
                value=token_bundle.refresh_token,
                access_token=token_bundle.access_token,
                access_token_expires_at=token_bundle.access_token_expires_at,
                rotated_at=None,
            )
            service.session.add(credential)
        else:
            credential.auth_kind = JIRA_REFRESH_TOKEN_CREDENTIAL_KIND
            credential.env_ref = None
            credential.value = token_bundle.refresh_token
            credential.access_token = token_bundle.access_token
            credential.access_token_expires_at = token_bundle.access_token_expires_at
            credential.rotated_at = datetime.now(tz=UTC)

        service.session.add(
            AuditEvent(
                event_name="connector.oauth_completed",
                actor_type=AuditActorType.USER,
                actor_id=actor.email,
                request_id=request_id,
                target_type="connector",
                target_id=str(connector.id),
                metadata_json={
                    "provider": "jira",
                    "credential_action": credential_action,
                    "access_token_expires_at": token_bundle.access_token_expires_at.isoformat(),
                },
            )
        )
        connector.config_json = {
            **dict(connector.config_json or {}),
            "jira_acl_capabilities": probe_jira_acl_capabilities(
                service=service,
                connector=connector,
                credential=credential,
                actor_email=actor.email,
            ),
        }
        service.session.commit()
        service.session.refresh(connector)
        return service._serialize_connector(connector)

    def list_user_connections(self, *, service, actor: CurrentActor) -> list[dict[str, object]]:
        actor = ensure_actor_persisted(service.session, actor)
        connectors = service.session.execute(
            select(Connector).where(Connector.connector_type == "jira").order_by(Connector.name.asc())
        ).scalars().all()
        return [serialize_user_plugin_connection(service=service, connector=connector, actor=actor) for connector in connectors]

    def start_user_auth(
        self,
        *,
        service,
        connector_id: UUID,
        redirect_uri: str,
        actor: CurrentActor,
        request_id: str,
    ) -> dict[str, str]:
        connector = service._get_connector_model(connector_id)
        actor = ensure_actor_persisted(service.session, actor)
        if actor.user_id is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Persisted actor is required for Jira OAuth.")
        if not is_workspace_jira_connector_ready(service=service, connector=connector):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="The workspace Jira connector is not ready.")

        settings = get_settings()
        authorization_url, state = build_jira_oauth_authorization_url(
            settings=settings,
            connector_id=str(connector.id),
            redirect_uri=redirect_uri,
        )
        service.session.add(
            AuditEvent(
                event_name="user.jira_oauth_started",
                actor_type=AuditActorType.USER,
                actor_id=actor.email,
                request_id=request_id,
                target_type="connector",
                target_id=str(connector.id),
                metadata_json={"provider": "jira", "redirect_uri": redirect_uri},
            )
        )
        service.session.commit()
        return {"authorization_url": authorization_url, "state": state}

    def complete_user_auth(
        self,
        *,
        service,
        connector_id: UUID,
        code: str,
        state: str,
        redirect_uri: str,
        actor: CurrentActor,
        request_id: str,
    ) -> dict[str, object]:
        connector = service._get_connector_model(connector_id)
        actor = ensure_actor_persisted(service.session, actor)
        if actor.user_id is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Persisted actor is required for Jira OAuth.")
        if not is_workspace_jira_connector_ready(service=service, connector=connector):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="The workspace Jira connector is not ready.")

        settings = get_settings()
        verify_jira_oauth_state(
            settings=settings,
            state=state,
            connector_id=str(connector.id),
            redirect_uri=redirect_uri,
        )
        token_bundle = exchange_jira_authorization_code(
            settings=settings,
            code=code,
            redirect_uri=redirect_uri,
        )
        base_url = connector.config_json.get("base_url")
        if not isinstance(base_url, str) or not base_url.strip():
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Jira connector is missing base_url config.")
        resource = resolve_jira_oauth_resource(access_token=token_bundle.access_token, base_url=base_url)
        if resource.url.rstrip("/") != base_url.rstrip("/"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The Jira account does not have access to the Jira site configured on this connector.",
            )
        api_base_url = f"https://api.atlassian.com/ex/jira/{resource.cloud_id}"
        jira_user = get_jira_current_user(
            api_base_url=api_base_url,
            access_token=token_bundle.access_token,
        )
        now = datetime.now(tz=UTC)

        credential = service._get_user_oauth_credential_model_by_provider(connector_id=connector.id, user_id=actor.user_id, provider="jira")
        if credential is None:
            credential = ConnectorUserOAuthCredential(
                connector_id=connector.id,
                user_id=actor.user_id,
                provider="jira",
            )
            service.session.add(credential)
            service.session.flush()
        credential.resource_url = resource.url
        credential.cloud_id = resource.cloud_id
        account_id = jira_user.get("accountId")
        if not isinstance(account_id, str) or not account_id.strip():
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Jira current user lookup returned an invalid accountId.")
        credential.external_account_id = account_id
        display_name = jira_user.get("displayName")
        email = jira_user.get("emailAddress")
        credential.display_name = display_name if isinstance(display_name, str) else None
        credential.email = email if isinstance(email, str) else None
        credential.scopes_json = [scope for scope in str(JIRA_OAUTH_SCOPES).split() if scope]
        credential.refresh_token = token_bundle.refresh_token
        credential.access_token = token_bundle.access_token
        credential.access_token_expires_at = token_bundle.access_token_expires_at
        credential.status = "connected"
        credential.last_verified_at = now
        credential.last_error = None
        credential.revoked_at = None

        upsert_jira_actor_identity_from_user_profile(
            service=service,
            connector=connector,
            user_id=actor.user_id,
            jira_user=jira_user,
            api_base_url=api_base_url,
            access_token=token_bundle.access_token,
            now=now,
        )
        service.session.add(
            AuditEvent(
                event_name="user.jira_oauth_completed",
                actor_type=AuditActorType.USER,
                actor_id=actor.email,
                request_id=request_id,
                target_type="connector",
                target_id=str(connector.id),
                metadata_json={
                    "provider": "jira",
                    "user_id": str(actor.user_id),
                    "jira_account_id": credential.external_account_id,
                },
            )
        )
        service.session.commit()
        return serialize_user_plugin_connection(service=service, connector=connector, actor=actor)

    def disconnect_user_auth(
        self,
        *,
        service,
        connector_id: UUID,
        actor: CurrentActor,
        request_id: str,
    ) -> dict[str, object]:
        connector = service._get_connector_model(connector_id)
        actor = ensure_actor_persisted(service.session, actor)
        if actor.user_id is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Persisted actor is required for Jira OAuth.")
        credential = service._get_user_oauth_credential_model_by_provider(connector_id=connector.id, user_id=actor.user_id, provider="jira")
        now = datetime.now(tz=UTC)
        if credential is not None:
            credential.status = "revoked"
            credential.refresh_token = None
            credential.access_token = None
            credential.access_token_expires_at = None
            credential.last_error = None
            credential.revoked_at = now
            service.session.add(credential)

        service.session.add(
            AuditEvent(
                event_name="user.jira_oauth_disconnected",
                actor_type=AuditActorType.USER,
                actor_id=actor.email,
                request_id=request_id,
                target_type="connector",
                target_id=str(connector.id),
                metadata_json={"provider": "jira", "user_id": str(actor.user_id)},
            )
        )
        service.session.commit()
        return serialize_user_plugin_connection(service=service, connector=connector, actor=actor)

    def sync_actor_identity(
        self,
        *,
        service,
        connector_id: UUID,
        actor: CurrentActor,
        request_id: str,
    ) -> dict[str, object]:
        connector = service._get_connector_model(connector_id)
        credential = service._get_connector_credential_model(connector.id)
        if credential is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Jira connector credentials are required.")

        actor = ensure_actor_persisted(service.session, actor)
        if actor.user_id is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Persisted actor is required for Jira identity sync.")

        access_token, api_base_url = resolve_jira_access_token_and_api_base_url(
            service=service,
            connector=connector,
            credential=credential,
        )
        jira_user = find_jira_user_by_email(
            api_base_url=api_base_url,
            access_token=access_token,
            email=actor.email,
        )
        if jira_user is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="A Jira account matching the current user could not be resolved for this connector.",
            )

        account_id = jira_user.get("accountId")
        if not isinstance(account_id, str) or not account_id.strip():
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Jira user lookup returned an invalid accountId.")
        display_name = jira_user.get("displayName") if isinstance(jira_user.get("displayName"), str) else None
        external_email = jira_user.get("emailAddress") if isinstance(jira_user.get("emailAddress"), str) else None
        now = datetime.now(tz=UTC)
        metadata_json = {"lookup_strategy": "email_exact", "lookup_email": actor.email}
        identity = service._get_connector_actor_identity_model_by_kind(
            connector_id=connector.id,
            user_id=actor.user_id,
            identity_kind=ConnectorActorIdentityKind.JIRA_ACCOUNT.value,
        )
        if identity is None:
            identity = ConnectorActorIdentity(
                connector_id=connector.id,
                user_id=actor.user_id,
                identity_kind=ConnectorActorIdentityKind.JIRA_ACCOUNT,
                external_user_id=account_id,
                external_email=external_email,
                display_name=display_name,
                metadata_json=metadata_json,
                last_verified_at=now,
            )
            service.session.add(identity)
            service.session.flush()
        else:
            identity.external_user_id = account_id
            identity.external_email = external_email
            identity.display_name = display_name
            identity.metadata_json = metadata_json
            identity.last_verified_at = now

        group_principals = list_jira_user_groups(
            api_base_url=api_base_url,
            access_token=access_token,
            account_id=account_id,
        )
        service.session.execute(
            delete(ConnectorActorPrincipal).where(
                ConnectorActorPrincipal.connector_actor_identity_id == identity.id,
            )
        )
        principal_summaries: list[dict[str, object]] = []
        for group in group_principals:
            principal = ConnectorActorPrincipal(
                connector_actor_identity_id=identity.id,
                principal_kind=ConnectorActorPrincipalKind.JIRA_GROUP,
                external_principal_id=str(group.get("groupId")),
                display_name=group.get("name") if isinstance(group.get("name"), str) else None,
                metadata_json={},
                last_verified_at=now,
            )
            service.session.add(principal)
            principal_summaries.append(
                {
                    "principal_kind": principal.principal_kind.value,
                    "external_principal_id": principal.external_principal_id,
                    "display_name": principal.display_name,
                    "metadata_json": {},
                    "last_verified_at": now,
                }
            )

        service.session.add(
            AuditEvent(
                event_name="connector.jira_identity_synced",
                actor_type=AuditActorType.USER,
                actor_id=actor.email,
                request_id=request_id,
                target_type="connector",
                target_id=str(connector.id),
                metadata_json={
                    "user_id": str(actor.user_id),
                    "external_user_id": account_id,
                    "group_count": len(principal_summaries),
                    "lookup_strategy": "email_exact",
                },
            )
        )
        service.session.commit()
        return {
            "connector_id": connector.id,
            "user_id": actor.user_id,
            "identity_kind": identity.identity_kind.value,
            "external_user_id": identity.external_user_id,
            "external_email": identity.external_email,
            "display_name": identity.display_name,
            "metadata_json": dict(identity.metadata_json or {}),
            "last_verified_at": identity.last_verified_at,
            "principals": principal_summaries,
        }

    def list_resource(self, *, service, connector_id: UUID, resource_key: str) -> object:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Plugin resource '{resource_key}' is not available for Jira.")

    def run_action(self, *, service, connector_id: UUID, action_key: str, payload: dict[str, object], actor: CurrentActor, request_id: str) -> object:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Plugin action '{action_key}' is not available for Jira.")

    def get_tool_definitions(self) -> Sequence:
        return JIRA_TOOL_DEFINITIONS

    def build_chat_tools(self, *, session, retrieval_service, secret_resolver, approval_service, session_factory) -> Sequence[Any]:
        return (
            JiraSearchTool(retrieval_service),
            JiraIssueReadTool(session=session, secret_resolver=secret_resolver, transport=UrlLibHttpTransport(), session_factory=session_factory),
            JiraWriteActionTool(approval_service=approval_service),
        )

    def build_isolated_chat_tool(self, *, tool_name: str, tool_registry) -> tuple[Any, Any | None]:
        from app.db.session import SessionLocal
        from app.retrieval.service import RetrievalService

        if tool_name == "jira_search_issues":
            session = SessionLocal()
            return (
                JiraSearchTool(RetrievalService(session=session, embedding_provider=tool_registry.retrieval_service.embedding_provider)),
                session,
            )
        if tool_name == "jira_read_issue":
            session = SessionLocal()
            return (
                JiraIssueReadTool(
                    session=session,
                    secret_resolver=tool_registry.secret_resolver,
                    transport=UrlLibHttpTransport(),
                    session_factory=SessionLocal,
                    request_timeout_seconds=tool_registry.read_request_timeout_seconds,
                ),
                session,
            )
        if tool_name == "jira_update_issue":
            try:
                write_tool = tool_registry.get_tool_by_name("jira_update_issue")
            except ValueError as exc:
                raise ValueError("Jira write tool is not configured.") from exc
            if write_tool is None:
                raise ValueError("Jira write tool is not configured.")
            return write_tool, None
        raise ValueError(f"Unsupported Jira plugin tool: {tool_name}")

    def build_approval_connector_record(self, *, service, connector, actor: CurrentActor) -> dict[str, object] | None:
        return build_jira_approval_connector_record(
            session=service.session,
            connector=connector,
            actor=actor,
        )

    def validate_approval_request_payload(self, *, tool_name: str, request_payload: dict[str, object]) -> dict[str, object]:
        return validate_jira_approval_request_payload(tool_name=tool_name, request_payload=request_payload)

    def build_approval_source_url(self, *, connector, request_payload: object) -> str | None:
        if connector.connector_type != "jira":
            return None
        if not isinstance(request_payload, dict):
            return None
        issue_key = request_payload.get("issue_key")
        if not isinstance(issue_key, str) or not issue_key.strip():
            return None
        base_url = (connector.config_json or {}).get("base_url")
        if not isinstance(base_url, str) or not base_url.strip():
            return None
        return f"{base_url.rstrip('/')}/browse/{issue_key.strip()}"

    def execute_approval(self, *, service, approval, secret_resolver, transport) -> dict[str, object]:
        return JiraApprovalExecutor(
            session=service.session,
            secret_resolver=secret_resolver,
            transport=transport,
        ).execute(approval)

    def authorize_retrieval_candidate(
        self,
        *,
        service,
        candidate,
        principal_ids: Sequence[str],
        actor: CurrentActor | None,
    ) -> PluginRetrievalAuthorizationResult:
        from app.auth.service import ensure_actor_persisted
        from data_genie_plugin_jira.api.acl import JiraAclAuthorizer
        from app.retrieval.service import RetrievedChunkCandidate

        resolved_actor = actor
        if resolved_actor is not None and resolved_actor.user_id is None:
            resolved_actor = ensure_actor_persisted(service.session, resolved_actor)

        decision = JiraAclAuthorizer(service.session).evaluate(
            connector_id=candidate.connector_id,
            user_id=None if resolved_actor is None else resolved_actor.user_id,
            user_email=None if resolved_actor is None else resolved_actor.email,
            document_metadata=candidate.document_metadata,
            chunk_metadata=candidate.chunk_metadata,
        )
        if (
            not decision.allowed
            and decision.reason_code in {"missing_jira_acl_metadata", "missing_identity_mapping"}
            and set(principal_ids).intersection(candidate.allowed_principal_ids)
        ):
            return PluginRetrievalAuthorizationResult(
                candidate=candidate,
                reason_code="allowed_legacy_principal_acl",
            )
        if not decision.allowed:
            return PluginRetrievalAuthorizationResult(candidate=None, reason_code=decision.reason_code)
        return PluginRetrievalAuthorizationResult(
            candidate=RetrievedChunkCandidate(
                chunk_id=candidate.chunk_id,
                document_id=candidate.document_id,
                connector_id=candidate.connector_id,
                connector_type=candidate.connector_type,
                title=candidate.title,
                source_url=candidate.source_url,
                citation_text=candidate.citation_text,
                content=candidate.content,
                allowed_principal_ids=tuple(principal_ids),
                document_metadata=candidate.document_metadata,
                chunk_metadata=candidate.chunk_metadata,
                source_updated_at=candidate.source_updated_at,
                chunk_index=candidate.chunk_index,
                vector_distance=candidate.vector_distance,
                vector_rank=candidate.vector_rank,
                lexical_rank=candidate.lexical_rank,
            ),
            reason_code=decision.reason_code,
        )

    def build_connector_plugin_health(
        self,
        *,
        service,
        connector,
        latest_sync_stats: Mapping[str, object],
    ) -> dict[str, object]:
        del service
        jira_acl_capabilities = None
        if isinstance(connector.config_json, dict):
            raw_jira_acl_capabilities = connector.config_json.get("jira_acl_capabilities")
            if isinstance(raw_jira_acl_capabilities, dict):
                jira_acl_capabilities = dict(raw_jira_acl_capabilities)
        return {
            "jira": {
                "acl_capabilities": jira_acl_capabilities,
                "acl_mode": _read_string(latest_sync_stats.get("jira_acl_mode")),
                "acl_unresolved_holder_count": _read_int(latest_sync_stats.get("jira_acl_unresolved_holder_count")) or 0,
                "acl_unresolved_holder_types": _read_string_list(
                    latest_sync_stats.get("jira_acl_unresolved_holder_types")
                ),
                "acl_resolution_warning_count": _read_int(
                    latest_sync_stats.get("jira_acl_resolution_warning_count")
                ) or 0,
            }
        }

    def build_connector_attention_reasons(
        self,
        *,
        service,
        connector,
        latest_sync_stats: Mapping[str, object],
        plugin_health: Mapping[str, object],
    ) -> Sequence[str]:
        del service, connector, latest_sync_stats
        jira_health = _read_nested_mapping(plugin_health, "jira")
        jira_acl_mode = _read_string(jira_health.get("acl_mode"))
        jira_acl_unresolved_holder_count = _read_int(jira_health.get("acl_unresolved_holder_count")) or 0
        jira_acl_capability_mode = _read_string(_read_nested_mapping(jira_health, "acl_capabilities").get("mode"))
        reasons: list[str] = []
        if jira_acl_mode == "partial_fail_closed" or jira_acl_unresolved_holder_count > 0:
            reasons.append("jira_acl_incomplete")
        if jira_acl_capability_mode not in (None, "full"):
            reasons.append("jira_acl_capability_incomplete")
        return reasons


def _read_nested_mapping(value: Mapping[str, object] | None, key: str) -> Mapping[str, object]:
    if value is None:
        return {}
    nested = value.get(key)
    return nested if isinstance(nested, Mapping) else {}



