from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.approvals.secrets import EnvironmentSecretResolver, SecretResolver
from app.approvals.transport import HttpTransport, UrlLibHttpTransport
from app.auth.service import CurrentActor, ensure_actor_persisted
from data_genie_plugin_base.api_runtime import get_plugin_registry
from data_genie_plugin_base.api_runtime.base import supports_approvals
from app.db.models import (
    ActionApproval,
    ApprovalStatus,
    AuditActorType,
    AuditEvent,
    AuditSeverity,
    Connector,
    ConnectorStatus,
)
from data_genie_shared.parsing import utcnow as _utcnow

@dataclass(slots=True)
class ApprovalService:
    session: Session
    secret_resolver: SecretResolver
    transport: HttpTransport

    def list_approvals(self, *, actor: CurrentActor) -> list[dict[str, object]]:
        actor = ensure_actor_persisted(self.session, actor)
        statement = select(ActionApproval).order_by(ActionApproval.created_at.desc()).limit(50)
        if not actor.is_admin:
            statement = statement.where(ActionApproval.requested_by_user_id == actor.user_id)
        approvals = self.session.execute(statement).scalars().all()
        return [self._serialize_approval(approval) for approval in approvals]

    def list_approval_connectors(self, *, actor: CurrentActor) -> list[dict[str, object]]:
        actor = ensure_actor_persisted(self.session, actor)
        registry = get_plugin_registry()
        connectors = self.session.execute(select(Connector).order_by(Connector.name.asc())).scalars().all()
        records: list[dict[str, object]] = []
        for connector in connectors:
            try:
                plugin = registry.get_by_connector_type(connector.connector_type)
            except KeyError:
                continue
            if not supports_approvals(plugin):
                continue
            record = plugin.build_approval_connector_record(
                service=self,
                connector=connector,
                actor=actor,
            )
            if record is not None:
                records.append(record)
        return records

    def create_approval(
        self,
        *,
        connector_id: UUID,
        session_id: UUID | None = None,
        tool_name: str,
        request_payload: dict[str, object],
        actor: CurrentActor,
        request_id: str,
    ) -> dict[str, object]:
        actor = ensure_actor_persisted(self.session, actor)
        connector = self._get_connector_model(connector_id)
        plugin = self._get_plugin_for_approval_tool(tool_name=tool_name)
        if connector.connector_type != plugin.connector_type:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Tool {tool_name!r} is not available for this connector.",
            )
        validated_payload = plugin.validate_approval_request_payload(tool_name=tool_name, request_payload=request_payload)
        self._ensure_plugin_approval_ready(connector=connector, actor=actor)

        approval = ActionApproval(
            session_id=session_id,
            requested_by_user_id=actor.user_id,
            status=ApprovalStatus.PENDING,
            tool_name=tool_name,
            request_payload_json={
                **validated_payload,
                "connector_id": str(connector.id),
            },
        )
        self.session.add(approval)
        self.session.add(
            AuditEvent(
                event_name="approval.requested",
                actor_type=AuditActorType.USER,
                actor_id=actor.email,
                severity=AuditSeverity.INFO,
                request_id=request_id,
                target_type="approval",
                target_id=str(approval.id),
                metadata_json={
                    "tool_name": tool_name,
                    "connector_id": str(connector.id),
                    "session_id": None if session_id is None else str(session_id),
                },
            )
        )
        self.session.commit()
        self.session.refresh(approval)
        return self._serialize_approval(approval)

    def create_tool_approval(
        self,
        *,
        session_id: UUID | None,
        tool_name: str,
        request_payload: dict[str, object],
        actor: CurrentActor,
        request_id: str,
    ) -> dict[str, object]:
        actor = ensure_actor_persisted(self.session, actor)
        plugin = self._get_plugin_for_approval_tool(tool_name=tool_name)
        connector = self._select_preferred_approval_connector(actor=actor, plugin_id=plugin.plugin_id)
        if connector is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No {plugin.metadata.label} connector is available.")
        approval = self.create_approval(
            connector_id=connector.id,
            session_id=session_id,
            tool_name=tool_name,
            request_payload=request_payload,
            actor=actor,
            request_id=request_id,
        )
        source_url = plugin.build_approval_source_url(
            connector=connector,
            request_payload=approval.get("request_payload_json"),
        )
        if source_url:
            approval["source_url"] = source_url
        return approval

    def create_chat_tool_approval(
        self,
        *,
        session_id: UUID | None,
        tool_name: str,
        request_payload: dict[str, object],
        actor: CurrentActor,
        request_id: str,
    ) -> dict[str, object]:
        return self.create_tool_approval(
            session_id=session_id,
            tool_name=tool_name,
            request_payload=request_payload,
            actor=actor,
            request_id=request_id,
        )

    def update(
        self,
        *,
        approval_id: UUID,
        request_payload: dict[str, object],
        actor: CurrentActor,
        request_id: str,
    ) -> dict[str, object]:
        actor = ensure_actor_persisted(self.session, actor)
        approval = self._get_approval_model(approval_id)
        self._ensure_actor_can_manage_approval(approval=approval, actor=actor)
        if approval.status != ApprovalStatus.PENDING:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Approval is not pending.")
        plugin = self._get_plugin_for_existing_approval(approval)
        validated_payload = plugin.validate_approval_request_payload(
            tool_name=approval.tool_name,
            request_payload={**request_payload, "connector_id": approval.request_payload_json.get("connector_id")},
        )
        approval.request_payload_json = {
            **validated_payload,
            "connector_id": approval.request_payload_json.get("connector_id"),
        }
        self.session.add(
            AuditEvent(
                event_name="approval.updated",
                actor_type=AuditActorType.USER,
                actor_id=actor.email,
                severity=AuditSeverity.INFO,
                request_id=request_id,
                target_type="approval",
                target_id=str(approval.id),
                metadata_json={},
            )
        )
        self.session.commit()
        self.session.refresh(approval)
        return self._serialize_approval(approval)

    def approve(
        self,
        *,
        approval_id: UUID,
        actor: CurrentActor,
        request_id: str,
        reason: str | None = None,
    ) -> dict[str, object]:
        actor = ensure_actor_persisted(self.session, actor)
        approval = self._get_approval_model(approval_id)
        self._ensure_actor_can_manage_approval(approval=approval, actor=actor)
        if approval.status != ApprovalStatus.PENDING:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Approval is not pending.")

        approval.status = ApprovalStatus.APPROVED
        approval.approved_by_user_id = actor.user_id
        approval.approved_at = _utcnow()
        approval.error_message = None
        self.session.add(
            AuditEvent(
                event_name="approval.approved",
                actor_type=AuditActorType.USER,
                actor_id=actor.email,
                severity=AuditSeverity.INFO,
                request_id=request_id,
                target_type="approval",
                target_id=str(approval.id),
                metadata_json={"reason": reason},
            )
        )
        self.session.commit()
        self.session.refresh(approval)
        return self._serialize_approval(approval)

    def reject(
        self,
        *,
        approval_id: UUID,
        actor: CurrentActor,
        request_id: str,
        reason: str | None = None,
    ) -> dict[str, object]:
        actor = ensure_actor_persisted(self.session, actor)
        approval = self._get_approval_model(approval_id)
        self._ensure_actor_can_manage_approval(approval=approval, actor=actor)
        if approval.status != ApprovalStatus.PENDING:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Approval is not pending.")

        approval.status = ApprovalStatus.REJECTED
        approval.error_message = reason
        self.session.add(
            AuditEvent(
                event_name="approval.rejected",
                actor_type=AuditActorType.USER,
                actor_id=actor.email,
                severity=AuditSeverity.WARNING,
                request_id=request_id,
                target_type="approval",
                target_id=str(approval.id),
                metadata_json={"reason": reason},
            )
        )
        self.session.commit()
        self.session.refresh(approval)
        return self._serialize_approval(approval)

    def execute(
        self,
        *,
        approval_id: UUID,
        actor: CurrentActor,
        request_id: str,
    ) -> dict[str, object]:
        actor = ensure_actor_persisted(self.session, actor)
        approval = self._get_approval_model(approval_id)
        self._ensure_actor_can_manage_approval(approval=approval, actor=actor)
        if approval.status != ApprovalStatus.APPROVED:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Approval is not approved.")
        if approval.executed_at is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Approval has already been executed.")

        try:
            plugin = self._get_plugin_for_existing_approval(approval)
            result_payload = plugin.execute_approval(
                service=self,
                approval=approval,
                secret_resolver=self.secret_resolver,
                transport=self.transport,
            )
        except Exception as exc:
            approval.status = ApprovalStatus.FAILED
            approval.error_message = str(exc)
            self.session.add(
                AuditEvent(
                    event_name="approval.execution_failed",
                    actor_type=AuditActorType.USER,
                    actor_id=actor.email,
                    severity=AuditSeverity.ERROR,
                    request_id=request_id,
                    target_type="approval",
                    target_id=str(approval.id),
                    metadata_json={"error": str(exc)},
                )
            )
            self.session.commit()
            self.session.refresh(approval)
            return self._serialize_approval(approval)

        approval.status = ApprovalStatus.EXECUTED
        approval.executed_at = _utcnow()
        approval.result_payload_json = result_payload
        approval.error_message = None
        self.session.add(
            AuditEvent(
                event_name="approval.executed",
                actor_type=AuditActorType.USER,
                actor_id=actor.email,
                severity=AuditSeverity.INFO,
                request_id=request_id,
                target_type="approval",
                target_id=str(approval.id),
                metadata_json=result_payload,
            )
        )
        self.session.commit()
        self.session.refresh(approval)
        return self._serialize_approval(approval)

    def _get_approval_model(self, approval_id: UUID) -> ActionApproval:
        approval = self.session.get(ActionApproval, approval_id)
        if approval is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval not found.")
        return approval

    def _get_connector_model(self, connector_id: UUID) -> Connector:
        connector = self.session.get(Connector, connector_id)
        if connector is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Connector not found.")
        return connector

    def _ensure_plugin_approval_ready(self, *, connector: Connector, actor: CurrentActor) -> None:
        plugin = get_plugin_registry().get_by_connector_type(connector.connector_type)
        if not supports_approvals(plugin):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Approvals are not available for plugin {plugin.metadata.label}.",
            )
        record = plugin.build_approval_connector_record(
            service=self,
            connector=connector,
            actor=actor,
        )
        if record is None or not bool(record.get("workspace_connector_ready")):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"The workspace {plugin.metadata.label} connector is not ready.",
            )
        if actor.user_id is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Persisted actor is required.")

    def _select_preferred_approval_connector(self, *, actor: CurrentActor, plugin_id: str) -> Connector | None:
        registry = get_plugin_registry()
        plugin = registry.get_by_id(plugin_id)
        connectors = self.session.execute(
            select(Connector).where(Connector.connector_type == plugin.connector_type).order_by(Connector.name.asc())
        ).scalars().all()
        if not connectors:
            return None

        ranked: list[tuple[int, Connector]] = []
        for connector in connectors:
            if not supports_approvals(plugin):
                continue
            record = plugin.build_approval_connector_record(
                service=self,
                connector=connector,
                actor=actor,
            )
            if record is None:
                continue
            workspace_ready = bool(record.get("workspace_connector_ready"))
            user_ready = bool(record.get("user_auth_ready"))
            has_credentials = bool(record.get("has_credentials"))
            if user_ready:
                rank = 0
            elif connector.status == ConnectorStatus.ACTIVE and workspace_ready:
                rank = 1
            elif connector.status == ConnectorStatus.ACTIVE and has_credentials:
                rank = 2
            elif workspace_ready:
                rank = 3
            elif has_credentials:
                rank = 4
            else:
                rank = 5
            ranked.append((rank, connector))
        ranked.sort(key=lambda item: (item[0], item[1].name.casefold(), str(item[1].id)))
        return ranked[0][1]

    def _get_plugin_for_approval_tool(self, *, tool_name: str):
        registry = get_plugin_registry()
        for plugin in registry.list_plugins():
            if not supports_approvals(plugin):
                continue
            if any(tool.kind == "write" and tool.name == tool_name for tool in plugin.get_tool_definitions()):
                return plugin
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"Unsupported approval tool {tool_name!r}.")

    def _get_plugin_for_existing_approval(self, approval: ActionApproval):
        connector_id = approval.request_payload_json.get("connector_id")
        if not isinstance(connector_id, str):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Approval payload is missing connector_id.")
        connector = self._get_connector_model(UUID(connector_id))
        plugin = get_plugin_registry().get_by_connector_type(connector.connector_type)
        if not supports_approvals(plugin):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Approvals are not available for plugin {plugin.metadata.label}.",
            )
        if not any(tool.kind == "write" and tool.name == approval.tool_name for tool in plugin.get_tool_definitions()):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"Unsupported approval tool {approval.tool_name!r}.")
        return plugin

    @staticmethod
    def _ensure_actor_can_manage_approval(*, approval: ActionApproval, actor: CurrentActor) -> None:
        if actor.is_admin:
            return
        if actor.user_id is None or approval.requested_by_user_id != actor.user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You may only manage approvals that you requested.",
            )

    def _serialize_approval(self, approval: ActionApproval) -> dict[str, object]:
        connector_id = approval.request_payload_json.get("connector_id")
        plugin_id: str | None = None
        plugin_label: str | None = None
        if isinstance(connector_id, str):
            try:
                connector = self._get_connector_model(UUID(connector_id))
            except (ValueError, HTTPException):
                connector = None
            if connector is not None:
                try:
                    plugin = get_plugin_registry().get_by_connector_type(connector.connector_type)
                except KeyError:
                    plugin = None
                if plugin is not None:
                    plugin_id = plugin.plugin_id
                    plugin_label = plugin.metadata.label
        return {
            "id": str(approval.id),
            "session_id": None if approval.session_id is None else str(approval.session_id),
            "requested_by_user_id": None
            if approval.requested_by_user_id is None
            else str(approval.requested_by_user_id),
            "status": approval.status.value,
            "tool_name": approval.tool_name,
            "connector_id": connector_id if isinstance(connector_id, str) else None,
            "plugin_id": plugin_id,
            "plugin_label": plugin_label,
            "request_payload_json": dict(approval.request_payload_json or {}),
            "result_payload_json": dict(approval.result_payload_json or {}),
            "approved_by_user_id": None
            if approval.approved_by_user_id is None
            else str(approval.approved_by_user_id),
            "approved_at": approval.approved_at,
            "executed_at": approval.executed_at,
            "error_message": approval.error_message,
            "created_at": approval.created_at,
        }


def get_approval_service(session: Session) -> ApprovalService:
    return ApprovalService(
        session=session,
        secret_resolver=EnvironmentSecretResolver(),
        transport=UrlLibHttpTransport(),
    )



