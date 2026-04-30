from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any, Protocol, TypeGuard
from uuid import UUID

from data_genie_plugin_base import ConnectorType, CurrentActor
from data_genie_plugin_base.api_runtime.types import PluginMetadata, PluginRetrievalAuthorizationResult, PluginToolDefinitionSpec

if TYPE_CHECKING:
    from app.approvals.secrets import SecretResolver 
    from app.approvals.service import ApprovalService
    from app.approvals.transport import HttpTransport
    from app.connectors.service import ConnectorService
    from app.db.models import ActionApproval, Connector
    from app.retrieval.service import RetrievedChunkCandidate, RetrievalService


class ApplicationPluginDefaultsMixin:
    def normalize_config(self, config_json: dict[str, object]) -> dict[str, object]:
        return dict(config_json or {})

    def prepare_config_update(
        self,
        *,
        current_config_json: dict[str, object] | None,
        next_config_json: dict[str, object],
    ) -> dict[str, object]:
        del current_config_json
        return next_config_json


class ApplicationPlugin(Protocol):
    metadata: PluginMetadata

    def normalize_config(self, config_json: dict[str, object]) -> dict[str, object]:
        ...

    def validate_config(self, config_json: dict[str, object]) -> None:
        ...

    def prepare_config_update(
        self,
        *,
        current_config_json: dict[str, object] | None,
        next_config_json: dict[str, object],
    ) -> dict[str, object]:
        ...

    def after_credential_upsert(
        self,
        *,
        service: "ConnectorService",
        connector: "Connector",
        credential: Any | None,
        actor_email: str | None = None,
    ) -> None:
        ...

    def get_tool_definitions(self) -> Sequence[PluginToolDefinitionSpec]:
        ...

    @property
    def connector_type(self) -> ConnectorType:
        ...

    @property
    def plugin_id(self) -> str:
        ...


class AdminAuthPlugin(Protocol):
    def start_admin_auth(
        self,
        *,
        service: "ConnectorService",
        connector_id: UUID,
        redirect_uri: str,
        actor: CurrentActor,
        request_id: str,
    ) -> dict[str, str]:
        ...

    def complete_admin_auth(
        self,
        *,
        service: "ConnectorService",
        connector_id: UUID,
        code: str,
        state: str,
        redirect_uri: str,
        actor: CurrentActor,
        request_id: str,
    ) -> dict[str, object]:
        ...

class UserConnectionsPlugin(Protocol):
    def list_user_connections(
        self,
        *,
        service: "ConnectorService",
        actor: CurrentActor,
    ) -> list[dict[str, object]]:
        ...


class UserAuthPlugin(UserConnectionsPlugin, Protocol):
    def start_user_auth(
        self,
        *,
        service: "ConnectorService",
        connector_id: UUID,
        redirect_uri: str,
        actor: CurrentActor,
        request_id: str,
    ) -> dict[str, str]:
        ...

    def complete_user_auth(
        self,
        *,
        service: "ConnectorService",
        connector_id: UUID,
        code: str,
        state: str,
        redirect_uri: str,
        actor: CurrentActor,
        request_id: str,
    ) -> dict[str, object]:
        ...

    def disconnect_user_auth(
        self,
        *,
        service: "ConnectorService",
        connector_id: UUID,
        actor: CurrentActor,
        request_id: str,
    ) -> dict[str, object]:
        ...

class ActorIdentitySyncPlugin(Protocol):
    def sync_actor_identity(
        self,
        *,
        service: "ConnectorService",
        connector_id: UUID,
        actor: CurrentActor,
        request_id: str,
    ) -> dict[str, object]:
        ...

class ResourcePlugin(Protocol):
    def list_resource(self, *, service: "ConnectorService", connector_id: UUID, resource_key: str) -> object:
        ...

class ActionPlugin(Protocol):
    def run_action(
        self,
        *,
        service: "ConnectorService",
        connector_id: UUID,
        action_key: str,
        payload: dict[str, object],
        actor: CurrentActor,
        request_id: str,
    ) -> object:
        ...

class ChatToolPlugin(Protocol):
    def build_chat_tools(
        self,
        *,
        session,
        retrieval_service: "RetrievalService",
        secret_resolver: "SecretResolver",
        approval_service: "ApprovalService",
        session_factory,
    ) -> Sequence[Any]:
        ...

    def build_isolated_chat_tool(self, *, tool_name: str, tool_registry) -> tuple[Any, Any | None]:
        ...

class ApprovalPlugin(Protocol):
    def build_approval_connector_record(
        self,
        *,
        service: "ApprovalService",
        connector: "Connector",
        actor: CurrentActor,
    ) -> dict[str, object] | None:
        ...

    def validate_approval_request_payload(
        self,
        *,
        tool_name: str,
        request_payload: dict[str, object],
    ) -> dict[str, object]:
        ...

    def build_approval_source_url(
        self,
        *,
        connector: "Connector",
        request_payload: object,
    ) -> str | None:
        ...

    def execute_approval(
        self,
        *,
        service: "ApprovalService",
        approval: "ActionApproval",
        secret_resolver: "SecretResolver",
        transport: "HttpTransport",
    ) -> dict[str, object]:
        ...

class RetrievalAuthorizationPlugin(Protocol):
    def authorize_retrieval_candidate(
        self,
        *,
        service: "RetrievalService",
        candidate: "RetrievedChunkCandidate",
        principal_ids: Sequence[str],
        actor: CurrentActor | None,
    ) -> PluginRetrievalAuthorizationResult:
        ...

class ConnectorHealthPlugin(Protocol):
    def build_connector_plugin_health(
        self,
        *,
        service: "ConnectorService",
        connector: "Connector",
        latest_sync_stats: Mapping[str, object],
    ) -> dict[str, object]:
        ...

    def build_connector_attention_reasons(
        self,
        *,
        service: "ConnectorService",
        connector: "Connector",
        latest_sync_stats: Mapping[str, object],
        plugin_health: Mapping[str, object],
    ) -> Sequence[str]:
        ...

class _AdminAuthPlugin(ApplicationPlugin, AdminAuthPlugin, Protocol):
    pass


class _UserConnectionsPlugin(ApplicationPlugin, UserConnectionsPlugin, Protocol):
    pass


class _UserAuthPlugin(ApplicationPlugin, UserAuthPlugin, Protocol):
    pass


class _ActorIdentitySyncPlugin(ApplicationPlugin, ActorIdentitySyncPlugin, Protocol):
    pass


class _ResourcePlugin(ApplicationPlugin, ResourcePlugin, Protocol):
    pass


class _ActionPlugin(ApplicationPlugin, ActionPlugin, Protocol):
    pass


class _ChatToolPlugin(ApplicationPlugin, ChatToolPlugin, Protocol):
    pass


class _ApprovalPlugin(ApplicationPlugin, ApprovalPlugin, Protocol):
    pass


class _RetrievalAuthorizationPlugin(ApplicationPlugin, RetrievalAuthorizationPlugin, Protocol):
    pass


class _ConnectorHealthPlugin(ApplicationPlugin, ConnectorHealthPlugin, Protocol):
    pass


def supports_admin_auth(plugin: ApplicationPlugin) -> TypeGuard[_AdminAuthPlugin]:
    return hasattr(plugin, "start_admin_auth") and hasattr(plugin, "complete_admin_auth")


def supports_user_connections(plugin: ApplicationPlugin) -> TypeGuard[_UserConnectionsPlugin]:
    return hasattr(plugin, "list_user_connections")


def supports_user_auth(plugin: ApplicationPlugin) -> TypeGuard[_UserAuthPlugin]:
    return (
        hasattr(plugin, "list_user_connections")
        and hasattr(plugin, "start_user_auth")
        and hasattr(plugin, "complete_user_auth")
        and hasattr(plugin, "disconnect_user_auth")
    )


def supports_actor_identity_sync(plugin: ApplicationPlugin) -> TypeGuard[_ActorIdentitySyncPlugin]:
    return hasattr(plugin, "sync_actor_identity")


def supports_resource_access(plugin: ApplicationPlugin) -> TypeGuard[_ResourcePlugin]:
    return hasattr(plugin, "list_resource")


def supports_actions(plugin: ApplicationPlugin) -> TypeGuard[_ActionPlugin]:
    return hasattr(plugin, "run_action")


def supports_chat_tools(plugin: ApplicationPlugin) -> TypeGuard[_ChatToolPlugin]:
    return hasattr(plugin, "build_chat_tools") and hasattr(plugin, "build_isolated_chat_tool")


def supports_approvals(plugin: ApplicationPlugin) -> TypeGuard[_ApprovalPlugin]:
    return (
        hasattr(plugin, "build_approval_connector_record")
        and hasattr(plugin, "validate_approval_request_payload")
        and hasattr(plugin, "build_approval_source_url")
        and hasattr(plugin, "execute_approval")
    )


def supports_retrieval_authorization(plugin: ApplicationPlugin) -> TypeGuard[_RetrievalAuthorizationPlugin]:
    return hasattr(plugin, "authorize_retrieval_candidate")


def supports_connector_health(plugin: ApplicationPlugin) -> TypeGuard[_ConnectorHealthPlugin]:
    return hasattr(plugin, "build_connector_plugin_health") and hasattr(plugin, "build_connector_attention_reasons")
