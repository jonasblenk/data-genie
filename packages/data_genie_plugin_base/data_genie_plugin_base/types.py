from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID


ConnectorType = str


@dataclass(frozen=True, slots=True)
class NormalizedSourceDocument:
    connector_type: ConnectorType
    external_id: str
    title: str
    text: str
    source_url: str | None
    mime_type: str | None
    updated_at: str | None
    allowed_principal_ids: tuple[str, ...]
    metadata: dict[str, Any]

    @property
    def source_document_id(self) -> str:
        return f"{self.connector_type}:{self.external_id}"


@dataclass(frozen=True, slots=True)
class ConnectorSyncPlan:
    connector_type: ConnectorType
    supports_mcp_actions: bool
    steps: tuple[str, ...]


@dataclass(slots=True)
class CurrentActor:
    email: str
    display_name: str
    identity_provider: str
    is_admin: bool
    is_auditor: bool
    principal_ids: list[str]
    external_subject: str | None = None
    user_id: UUID | None = None
    token_expires_at: datetime | None = None
    profile_image_url: str | None = None
