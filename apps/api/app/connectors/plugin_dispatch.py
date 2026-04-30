from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status

from app.auth.service import CurrentActor
from app.connectors.schemas import ConnectorPluginAuthStartResponse
from data_genie_plugin_base.api_runtime import get_plugin_registry
from data_genie_plugin_base.api_runtime.base import (
    supports_actions,
    supports_actor_identity_sync,
    supports_admin_auth,
    supports_resource_access,
    supports_user_auth,
    supports_user_connections,
)


def start_connector_plugin_auth(
    *,
    service,
    connector_id: UUID,
    plugin_id: str,
    redirect_uri: str,
    actor: CurrentActor,
    request_id: str,
) -> ConnectorPluginAuthStartResponse:
    connector = service._get_connector_model(connector_id)
    plugin = get_plugin_registry().get_by_id(plugin_id)
    _require_connector_plugin_match(connector, plugin)
    if not supports_admin_auth(plugin):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Admin auth is not available for plugin {plugin.metadata.label}.",
        )
    return ConnectorPluginAuthStartResponse.model_validate(plugin.start_admin_auth(
        service=service,
        connector_id=connector_id,
        redirect_uri=redirect_uri,
        actor=actor,
        request_id=request_id,
    ))


def complete_connector_plugin_auth(
    *,
    service,
    connector_id: UUID,
    plugin_id: str,
    code: str,
    state: str,
    redirect_uri: str,
    actor: CurrentActor,
    request_id: str,
) -> object:
    connector = service._get_connector_model(connector_id)
    plugin = get_plugin_registry().get_by_id(plugin_id)
    _require_connector_plugin_match(connector, plugin)
    if not supports_admin_auth(plugin):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Admin auth is not available for plugin {plugin.metadata.label}.",
        )
    return plugin.complete_admin_auth(
        service=service,
        connector_id=connector_id,
        code=code,
        state=state,
        redirect_uri=redirect_uri,
        actor=actor,
        request_id=request_id,
    )


def list_user_plugin_connections(*, service, plugin_id: str, actor: CurrentActor) -> list[dict[str, object]]:
    plugin = get_plugin_registry().get_by_id(plugin_id)
    if not supports_user_connections(plugin):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User connections are not available for plugin {plugin.metadata.label}.",
        )
    return plugin.list_user_connections(service=service, actor=actor)


def list_all_user_plugin_connections(*, service, actor: CurrentActor) -> list[dict[str, object]]:
    connections: list[dict[str, object]] = []
    for plugin in sorted(get_plugin_registry().list_plugins(), key=lambda entry: (entry.metadata.label.lower(), entry.metadata.plugin_id)):
        if not supports_user_connections(plugin):
            continue
        connections.extend(plugin.list_user_connections(service=service, actor=actor))
    return sorted(
        connections,
        key=lambda item: (
            str(item.get("plugin_label") or "").lower(),
            str(item.get("connector_name") or "").lower(),
            str(item.get("connector_id") or ""),
        ),
    )


def start_user_plugin_auth(
    *,
    service,
    plugin_id: str,
    connector_id: UUID,
    redirect_uri: str,
    actor: CurrentActor,
    request_id: str,
) -> dict[str, str]:
    plugin = get_plugin_registry().get_by_id(plugin_id)
    if not supports_user_auth(plugin):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User auth is not available for plugin {plugin.metadata.label}.",
        )
    return plugin.start_user_auth(
        service=service,
        connector_id=connector_id,
        redirect_uri=redirect_uri,
        actor=actor,
        request_id=request_id,
    )


def complete_user_plugin_auth(
    *,
    service,
    plugin_id: str,
    connector_id: UUID,
    code: str,
    state: str,
    redirect_uri: str,
    actor: CurrentActor,
    request_id: str,
) -> dict[str, object]:
    plugin = get_plugin_registry().get_by_id(plugin_id)
    if not supports_user_auth(plugin):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User auth is not available for plugin {plugin.metadata.label}.",
        )
    return plugin.complete_user_auth(
        service=service,
        connector_id=connector_id,
        code=code,
        state=state,
        redirect_uri=redirect_uri,
        actor=actor,
        request_id=request_id,
    )


def disconnect_user_plugin_auth(
    *,
    service,
    plugin_id: str,
    connector_id: UUID,
    actor: CurrentActor,
    request_id: str,
) -> dict[str, object]:
    plugin = get_plugin_registry().get_by_id(plugin_id)
    if not supports_user_auth(plugin):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User auth is not available for plugin {plugin.metadata.label}.",
        )
    return plugin.disconnect_user_auth(
        service=service,
        connector_id=connector_id,
        actor=actor,
        request_id=request_id,
    )


def sync_connector_plugin_identity(
    *,
    service,
    plugin_id: str,
    connector_id: UUID,
    actor: CurrentActor,
    request_id: str,
) -> dict[str, object]:
    plugin = get_plugin_registry().get_by_id(plugin_id)
    if not supports_actor_identity_sync(plugin):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Identity sync is not available for plugin {plugin.metadata.label}.",
        )
    return plugin.sync_actor_identity(
        service=service,
        connector_id=connector_id,
        actor=actor,
        request_id=request_id,
    )


def list_connector_plugin_resource(
    *,
    service,
    connector_id: UUID,
    plugin_id: str,
    resource_key: str,
) -> object:
    connector = service._get_connector_model(connector_id)
    plugin = get_plugin_registry().get_by_id(plugin_id)
    _require_connector_plugin_match(connector, plugin)
    if not supports_resource_access(plugin):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Plugin resources are not available for plugin {plugin.metadata.label}.",
        )
    return plugin.list_resource(service=service, connector_id=connector_id, resource_key=resource_key)


def run_connector_plugin_action(
    *,
    service,
    connector_id: UUID,
    plugin_id: str,
    action_key: str,
    payload: dict[str, object],
    actor: CurrentActor,
    request_id: str,
) -> object:
    connector = service._get_connector_model(connector_id)
    plugin = get_plugin_registry().get_by_id(plugin_id)
    _require_connector_plugin_match(connector, plugin)
    if not supports_actions(plugin):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Plugin actions are not available for plugin {plugin.metadata.label}.",
        )
    return plugin.run_action(
        service=service,
        connector_id=connector_id,
        action_key=action_key,
        payload=payload,
        actor=actor,
        request_id=request_id,
    )


def _require_connector_plugin_match(connector, plugin) -> None:
    if connector.connector_type != plugin.connector_type:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Connector does not match requested plugin.")
