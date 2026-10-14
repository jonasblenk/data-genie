from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


def postgres_enum(enum_cls: type[enum.Enum], *, name: str) -> Enum:
    return Enum(
        enum_cls,
        name=name,
        values_callable=lambda members: [str(member.value) for member in members],
    )


class PrincipalType(str, enum.Enum):
    USER = "user"
    GROUP = "group"


class IdentityProvider(str, enum.Enum):
    GOOGLE_WORKSPACE = "google_workspace"
    MICROSOFT_ENTRA = "microsoft_entra"
    DEVELOPMENT = "development"


class ChatRole(str, enum.Enum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class AuditActorType(str, enum.Enum):
    USER = "user"
    SERVICE = "service"
    SYSTEM = "system"


class AuditSeverity(str, enum.Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    SECURITY = "security"


class User(Base, TimestampMixin):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("email", name="uq_users_email"),
        UniqueConstraint("identity_provider", "external_subject", name="uq_users_provider_subject"),
        Index("ix_users_email", "email"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    profile_image_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    identity_provider: Mapped[IdentityProvider] = mapped_column(
        postgres_enum(IdentityProvider, name="identity_provider"), nullable=False
    )
    external_subject: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    is_admin: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    is_auditor: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Principal(Base, TimestampMixin):
    __tablename__ = "principals"
    __table_args__ = (
        UniqueConstraint("provider", "external_id", name="uq_principals_provider_external_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    principal_type: Mapped[PrincipalType] = mapped_column(
        postgres_enum(PrincipalType, name="principal_type"), nullable=False
    )
    provider: Mapped[IdentityProvider] = mapped_column(
        postgres_enum(IdentityProvider, name="identity_provider"), nullable=False
    )
    external_id: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)


class UserPrincipal(Base):
    __tablename__ = "user_principals"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    principal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("principals.id", ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AppSetting(Base, TimestampMixin):
    __tablename__ = "app_settings"
    __table_args__ = (UniqueConstraint("setting_key", name="uq_app_settings_setting_key"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    setting_key: Mapped[str] = mapped_column(String(128), nullable=False)
    value_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class ChatSession(Base, TimestampMixin):
    __tablename__ = "chat_sessions"
    __table_args__ = (
        UniqueConstraint("user_id", "pseudo_id", name="uq_chat_sessions_user_pseudo_id"),
        Index(
            "ix_chat_sessions_user_updated_created_id", "user_id", "updated_at", "created_at", "id"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    pseudo_id: Mapped[str] = mapped_column(String(2), nullable=False)
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    chat_mode: Mapped[str] = mapped_column(
        String(32), nullable=False, default="general", server_default="general"
    )
    connector_types_json: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default="[]"
    )
    selected_model_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (Index("ix_chat_messages_session_created_at", "session_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[ChatRole] = mapped_column(
        postgres_enum(ChatRole, name="chat_role"), nullable=False
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    citations_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default="[]"
    )
    tool_calls_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default="[]"
    )
    generation_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    generation_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    generation_usage_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    response_duration_seconds: Mapped[float | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    session: Mapped[ChatSession] = relationship(back_populates="messages")


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_events_event_name_created_at", "event_name", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_name: Mapped[str] = mapped_column(String(255), nullable=False)
    actor_type: Mapped[AuditActorType] = mapped_column(
        postgres_enum(AuditActorType, name="audit_actor_type"), nullable=False
    )
    actor_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    severity: Mapped[AuditSeverity] = mapped_column(
        postgres_enum(AuditSeverity, name="audit_severity"),
        nullable=False,
        default=AuditSeverity.INFO,
        server_default=AuditSeverity.INFO.value,
    )
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def build_audit_event(
    event_name: str,
    *,
    actor_type: AuditActorType,
    actor_id: str | None,
    target_type: str,
    target_id: str | uuid.UUID | None,
    request_id: str | None,
    metadata_json: dict[str, object] | None = None,
    severity: AuditSeverity = AuditSeverity.INFO,
) -> AuditEvent:
    return AuditEvent(
        event_name=event_name,
        actor_type=actor_type,
        actor_id=actor_id,
        request_id=request_id,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        metadata_json=metadata_json or {},
        severity=severity,
    )
