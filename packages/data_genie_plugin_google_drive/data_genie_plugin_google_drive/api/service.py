from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from uuid import UUID

from data_genie_plugin_base import CurrentActor
from app.db.models import ConnectorCredential
from data_genie_plugin_base import ConnectorType
from data_genie_plugin_base.api_runtime.types import PluginRetrievalAuthorizationResult
from data_genie_plugin_google_drive.api.admin import (
    add_google_drive_folder,
    enqueue_google_drive_folder_sync,
    list_google_drive_folders,
    preserve_google_drive_sync_state_for_scope_change,
    remove_google_drive_folder,
)
from data_genie_plugin_google_drive.api.config import (
    google_drive_scope_changed,
    normalize_google_drive_connector_config,
    validate_google_drive_connector_config,
)
from data_genie_plugin_google_drive.api.metadata import GOOGLE_DRIVE_PLUGIN_METADATA, GOOGLE_DRIVE_TOOL_DEFINITIONS
from data_genie_plugin_google_drive.api.tools import GoogleDriveDocumentTool, GoogleDriveSearchTool, UrlLibHttpTransport


class GoogleDrivePlugin:
    metadata = GOOGLE_DRIVE_PLUGIN_METADATA

    @property
    def connector_type(self) -> ConnectorType:
        return self.metadata.connector_type

    @property
    def plugin_id(self) -> str:
        return self.metadata.plugin_id

    def normalize_config(self, config_json: dict[str, object]) -> dict[str, object]:
        return normalize_google_drive_connector_config(config_json)

    def validate_config(self, config_json: dict[str, object]) -> None:
        validate_google_drive_connector_config(config_json)

    def prepare_config_update(
        self,
        *,
        current_config_json: dict[str, object] | None,
        next_config_json: dict[str, object],
    ) -> dict[str, object]:
        if not google_drive_scope_changed(current_config_json, next_config_json):
            return next_config_json
        return preserve_google_drive_sync_state_for_scope_change(
            current_config_json=current_config_json,
            next_config_json=next_config_json,
        )

    def after_credential_upsert(self, *, service, connector, credential: ConnectorCredential | None, actor_email: str | None = None) -> None:
        del service, connector, credential, actor_email

    def list_resource(self, *, service, connector_id: UUID, resource_key: str) -> object:
        from fastapi import HTTPException, status

        if resource_key == "folders":
            return list_google_drive_folders(service=service, connector_id=connector_id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Plugin resource '{resource_key}' is not available for Google Drive.")

    def run_action(
        self,
        *,
        service,
        connector_id: UUID,
        action_key: str,
        payload: dict[str, object],
        actor: CurrentActor,
        request_id: str,
    ) -> object:
        from fastapi import HTTPException, status

        folder_id = str(payload.get("folder_id") or "").strip()
        if action_key == "add-folder":
            return add_google_drive_folder(service=service, connector_id=connector_id, folder_id=folder_id, actor=actor, request_id=request_id)
        if action_key == "remove-folder":
            return remove_google_drive_folder(service=service, connector_id=connector_id, folder_id=folder_id, actor=actor, request_id=request_id)
        if action_key == "sync-folder":
            return enqueue_google_drive_folder_sync(service=service, connector_id=connector_id, folder_id=folder_id, actor=actor, request_id=request_id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Plugin action '{action_key}' is not available for Google Drive.")

    def get_tool_definitions(self) -> Sequence:
        return GOOGLE_DRIVE_TOOL_DEFINITIONS

    def build_chat_tools(self, *, session, retrieval_service, secret_resolver, approval_service, session_factory) -> Sequence[Any]:
        del approval_service
        return (
            GoogleDriveSearchTool(retrieval_service),
            GoogleDriveDocumentTool(session=session, secret_resolver=secret_resolver, transport=UrlLibHttpTransport(), session_factory=session_factory),
        )

    def build_isolated_chat_tool(self, *, tool_name: str, tool_registry) -> tuple[Any, Any | None]:
        from app.db.session import SessionLocal
        from app.retrieval.service import RetrievalService

        if tool_name == "google_drive_search_documents":
            session = SessionLocal()
            return (
                GoogleDriveSearchTool(RetrievalService(session=session, embedding_provider=tool_registry.retrieval_service.embedding_provider)),
                session,
            )
        if tool_name == "google_drive_read_document":
            session = SessionLocal()
            return (
                GoogleDriveDocumentTool(
                    session=session,
                    secret_resolver=tool_registry.secret_resolver,
                    transport=UrlLibHttpTransport(),
                    session_factory=SessionLocal,
                    request_timeout_seconds=tool_registry.read_request_timeout_seconds,
                ),
                session,
            )
        raise ValueError(f"Unsupported Google Drive plugin tool: {tool_name}")

    def authorize_retrieval_candidate(self, *, service, candidate, principal_ids, actor) -> PluginRetrievalAuthorizationResult:
        del service, principal_ids, actor
        return PluginRetrievalAuthorizationResult(candidate=candidate)

    def build_connector_plugin_health(
        self,
        *,
        service,
        connector,
        latest_sync_stats: Mapping[str, object],
    ) -> dict[str, object]:
        del service, connector, latest_sync_stats
        return {}

    def build_connector_attention_reasons(
        self,
        *,
        service,
        connector,
        latest_sync_stats: Mapping[str, object],
        plugin_health: Mapping[str, object],
    ) -> Sequence[str]:
        del service, connector, latest_sync_stats, plugin_health
        return ()
