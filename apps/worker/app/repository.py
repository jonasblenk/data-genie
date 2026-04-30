from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol, TypedDict
import uuid

from sqlalchemy import (
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import ARRAY, ENUM, JSONB, UUID
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import RowMapping
from pgvector.sqlalchemy import Vector
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.ingestion import ChunkCandidate
from app.normalizers import NormalizedSourceDocument
from data_genie_shared.parsing import coerce_datetime as _coerce_datetime, utcnow as _utcnow
metadata = MetaData()

connector_type_enum = String(50)
connector_status_enum = ENUM("pending", "active", "error", "disabled", name="connector_status", create_type=False)
sync_job_status_enum = ENUM(
    "queued", "running", "succeeded", "failed", "cancelled", name="sync_job_status", create_type=False
)
document_status_enum = ENUM("active", "deleted", "hidden", name="document_status", create_type=False)
audit_actor_type_enum = ENUM("user", "service", "system", name="audit_actor_type", create_type=False)
audit_severity_enum = ENUM("info", "warning", "error", "security", name="audit_severity", create_type=False)

connectors_table = Table(
    "connectors",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("connector_type", String(50), nullable=False),
    Column("name", String(255), nullable=False),
    Column("status", connector_status_enum, nullable=False),
    Column("config_json", JSONB, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

connector_credentials_table = Table(
    "connector_credentials",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("connector_id", UUID(as_uuid=True), nullable=False),
    Column("auth_kind", String(64), nullable=False),
    Column("env_ref", String(255), nullable=True),
    Column("value", Text, nullable=True),
    Column("rotated_at", DateTime(timezone=True), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

sync_jobs_table = Table(
    "sync_jobs",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("connector_id", UUID(as_uuid=True), nullable=False),
    Column("status", sync_job_status_enum, nullable=False),
    Column("triggered_by_user_id", UUID(as_uuid=True), nullable=True),
    Column("cursor_token", String(255), nullable=True),
    Column("stats_json", JSONB, nullable=False),
    Column("error_message", Text, nullable=True),
    Column("started_at", DateTime(timezone=True), nullable=True),
    Column("finished_at", DateTime(timezone=True), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

app_settings_table = Table(
    "app_settings",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("setting_key", String(128), nullable=False),
    Column("value_json", JSONB, nullable=False),
    Column("updated_by_user_id", UUID(as_uuid=True), nullable=True),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

source_documents_table = Table(
    "source_documents",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("connector_id", UUID(as_uuid=True), nullable=False),
    Column("external_id", String(255), nullable=False),
    Column("title", String(512), nullable=False),
    Column("source_url", Text, nullable=True),
    Column("mime_type", String(255), nullable=True),
    Column("checksum", String(128), nullable=True),
    Column("status", document_status_enum, nullable=False),
    Column("metadata_json", JSONB, nullable=False),
    Column("source_updated_at", DateTime(timezone=True), nullable=True),
    Column("last_indexed_at", DateTime(timezone=True), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

document_chunks_table = Table(
    "document_chunks",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("document_id", UUID(as_uuid=True), nullable=False),
    Column("chunk_index", Integer, nullable=False),
    Column("content", Text, nullable=False),
    Column("content_hash", String(128), nullable=False),
    Column("citation_text", Text, nullable=True),
    Column("embedding_model", String(128), nullable=True),
    Column("embedding", Vector(256), nullable=True),
    Column("metadata_json", JSONB, nullable=False),
    Column("allowed_principal_ids", ARRAY(String(255)), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

audit_events_table = Table(
    "audit_events",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("event_name", String(255), nullable=False),
    Column("actor_type", audit_actor_type_enum, nullable=False),
    Column("actor_id", String(255), nullable=True),
    Column("severity", audit_severity_enum, nullable=False),
    Column("request_id", String(64), nullable=True),
    Column("target_type", String(128), nullable=True),
    Column("target_id", String(255), nullable=True),
    Column("metadata_json", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)


@dataclass(frozen=True, slots=True, init=False)
class ConnectorRecord:
    id: uuid.UUID
    connector_type: str
    name: str
    status: str
    config_json: dict[str, object]
    credential_auth_kind: str | None = None
    credential_env_ref: str | None = None
    credential_value: str | None = None

    def __init__(
        self,
        *,
        id: uuid.UUID,
        connector_type: str,
        name: str,
        status: str,
        config_json: dict[str, object],
        credential_auth_kind: str | None = None,
        credential_env_ref: str | None = None,
        credential_value: str | None = None,
        credential_secret_ref: str | None = None,
        credential_stored_value: str | None = None,
    ) -> None:
        object.__setattr__(self, "id", id)
        object.__setattr__(self, "connector_type", connector_type)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "status", status)
        object.__setattr__(self, "config_json", config_json)
        object.__setattr__(self, "credential_auth_kind", credential_auth_kind)
        object.__setattr__(
            self,
            "credential_env_ref",
            credential_env_ref if credential_env_ref is not None else credential_secret_ref,
        )
        object.__setattr__(
            self,
            "credential_value",
            credential_value if credential_value is not None else credential_stored_value,
        )

    @property
    def credential_secret_ref(self) -> str | None:
        return self.credential_env_ref

    @property
    def credential_stored_value(self) -> str | None:
        return self.credential_value

    def with_config_json(self, config_json: dict[str, object]) -> "ConnectorRecord":
        return ConnectorRecord(
            id=self.id,
            connector_type=self.connector_type,
            name=self.name,
            status=self.status,
            config_json=config_json,
            credential_auth_kind=self.credential_auth_kind,
            credential_env_ref=self.credential_env_ref,
            credential_value=self.credential_value,
        )


@dataclass(frozen=True, slots=True)
class SyncJobRecord:
    id: uuid.UUID
    connector_id: uuid.UUID
    status: str
    cursor_token: str | None
    stats_json: dict[str, object]
    triggered_by_user_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class PersistedSourceDocument:
    id: uuid.UUID
    connector_id: uuid.UUID
    external_id: str
    title: str
    status: str
    source_url: str | None
    mime_type: str | None = None
    metadata_json: dict[str, Any] = field(default_factory=dict)


class SourceDocumentRow(TypedDict):
    id: uuid.UUID
    external_id: str
    title: str
    source_url: str | None
    mime_type: str | None
    metadata_json: dict[str, object] | None


class _MergeMetadataCallable(Protocol):
    def __call__(
        self,
        *,
        existing_metadata: dict[str, object] | None,
        next_metadata: dict[str, object],
    ) -> dict[str, object]:
        ...


class SyncRepository(Protocol):
    def claim_next_queued_job(self) -> SyncJobRecord | None:
        ...

    def get_job(self, job_id: uuid.UUID) -> SyncJobRecord | None:
        ...

    def requeue_stale_running_jobs(self, *, older_than_minutes: int) -> list[str]:
        ...

    def update_job_progress(
        self,
        *,
        job_id: uuid.UUID,
        stats_json: dict[str, object],
    ) -> None:
        ...

    def get_connector(self, connector_id: uuid.UUID) -> ConnectorRecord:
        ...

    def get_embedding_settings_value_json(self) -> dict[str, object] | None:
        ...

    def upsert_source_document(
        self,
        *,
        connector_id: uuid.UUID,
        document: NormalizedSourceDocument,
        checksum: str,
        merge_metadata: _MergeMetadataCallable | None = None,
    ) -> PersistedSourceDocument:
        ...

    def replace_document_chunks(
        self,
        *,
        document_id: uuid.UUID,
        chunks: Iterable[ChunkCandidate],
    ) -> None:
        ...

    def mark_missing_source_documents_deleted(
        self,
        *,
        connector_id: uuid.UUID,
        retained_external_ids: Iterable[str],
    ) -> tuple[PersistedSourceDocument, ...]:
        ...

    def mark_source_documents_deleted(
        self,
        *,
        connector_id: uuid.UUID,
        external_ids: Iterable[str],
    ) -> tuple[PersistedSourceDocument, ...]:
        ...

    def mark_source_documents_deleted_by_mime_type(
        self,
        *,
        connector_id: uuid.UUID,
        mime_types: Iterable[str],
    ) -> tuple[PersistedSourceDocument, ...]:
        ...

    def update_connector_status(
        self,
        *,
        connector_id: uuid.UUID,
        status: str,
    ) -> None:
        ...

    def rotate_connector_credential(
        self,
        *,
        connector_id: uuid.UUID,
        credential_value: str,
    ) -> None:
        ...

    def update_connector_sync_state(
        self,
        *,
        connector_id: uuid.UUID,
        cursor_token: str | None,
        metadata_json: dict[str, object],
    ) -> None:
        ...

    def list_active_source_documents(
        self,
        *,
        connector_id: uuid.UUID,
        external_ids: Iterable[str] | None = None,
    ) -> list[SourceDocumentRow]:
        ...

    def update_source_document_metadata(
        self,
        *,
        document_id: uuid.UUID,
        metadata_json: dict[str, object],
    ) -> None:
        ...

    def finalize_job(
        self,
        *,
        job_id: uuid.UUID,
        status: str,
        stats_json: dict[str, object],
        error_message: str | None = None,
    ) -> None:
        ...

    def record_audit_event(
        self,
        *,
        event_name: str,
        severity: str,
        target_type: str,
        target_id: str,
        metadata_json: dict[str, object],
        actor_type: str = "service",
        actor_id: str = "worker",
        request_id: str | None = None,
    ) -> None:
        ...


def _read_job_activity_at(
    *,
    stats_json: dict[str, object],
    started_at: datetime | None = None,
) -> datetime | None:
    last_progress_at = _coerce_datetime(stats_json.get("last_progress_at"))
    if last_progress_at is not None:
        return last_progress_at
    claimed_at = _coerce_datetime(stats_json.get("claimed_at"))
    if claimed_at is not None:
        return claimed_at
    return started_at


class SqlSyncRepository(SyncRepository):
    def __init__(self, database_url: str | None = None) -> None:
        settings = get_settings()
        self._engine = create_engine(database_url or settings.database_url, future=True, pool_pre_ping=True)
        self._session_factory = sessionmaker(
            bind=self._engine,
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )

    def claim_next_queued_job(self) -> SyncJobRecord | None:
        with self._session_factory.begin() as session:
            row = session.execute(
                select(sync_jobs_table)
                .where(sync_jobs_table.c.status == "queued")
                .order_by(sync_jobs_table.c.created_at.asc())
                .with_for_update(skip_locked=True)
                .limit(1)
            ).mappings().first()
            if row is None:
                return None

            stats_json = dict(row["stats_json"] or {})
            stats_json["claimed_at"] = _utcnow().isoformat()
            session.execute(
                update(sync_jobs_table)
                .where(sync_jobs_table.c.id == row["id"])
                .values(
                    status="running",
                    started_at=_utcnow(),
                    stats_json=stats_json,
                )
            )
            return SyncJobRecord(
                id=row["id"],
                connector_id=row["connector_id"],
                status="running",
                cursor_token=row["cursor_token"],
                stats_json=stats_json,
                triggered_by_user_id=row["triggered_by_user_id"],
            )

    def get_job(self, job_id: uuid.UUID) -> SyncJobRecord | None:
        with self._session_factory() as session:
            row = session.execute(
                select(sync_jobs_table).where(sync_jobs_table.c.id == job_id)
            ).mappings().first()
            if row is None:
                return None
            return SyncJobRecord(
                id=row["id"],
                connector_id=row["connector_id"],
                status=row["status"],
                cursor_token=row["cursor_token"],
                stats_json=dict(row["stats_json"] or {}),
                triggered_by_user_id=row["triggered_by_user_id"],
            )

    def requeue_stale_running_jobs(self, *, older_than_minutes: int) -> list[str]:
        cutoff = _utcnow() - timedelta(minutes=max(older_than_minutes, 1))
        with self._session_factory.begin() as session:
            rows = session.execute(
                select(sync_jobs_table)
                .where(
                    sync_jobs_table.c.status == "running",
                )
                .order_by(sync_jobs_table.c.started_at.asc())
            ).mappings().all()
            if not rows:
                return []

            requeued_job_ids: list[str] = []
            for row in rows:
                stats_json = dict(row["stats_json"] or {})
                activity_at = _read_job_activity_at(stats_json=stats_json, started_at=row["started_at"])
                if activity_at is None or activity_at > cutoff:
                    continue
                stats_json["requeued_at"] = _utcnow().isoformat()
                stats_json["requeue_reason"] = "stale_running_timeout"
                session.execute(
                    update(sync_jobs_table)
                    .where(sync_jobs_table.c.id == row["id"])
                    .values(
                        status="queued",
                        started_at=None,
                        stats_json=stats_json,
                    )
                )
                requeued_job_ids.append(str(row["id"]))
            return requeued_job_ids

    def update_job_progress(
        self,
        *,
        job_id: uuid.UUID,
        stats_json: dict[str, object],
    ) -> None:
        with self._session_factory.begin() as session:
            current_row = session.execute(
                select(sync_jobs_table.c.stats_json).where(sync_jobs_table.c.id == job_id)
            ).mappings().first()
            merged_stats_json = {
                **(dict(current_row["stats_json"] or {}) if current_row is not None else {}),
                **stats_json,
            }
            session.execute(
                update(sync_jobs_table)
                .where(sync_jobs_table.c.id == job_id)
                .values(stats_json=merged_stats_json)
            )

    def get_connector(self, connector_id: uuid.UUID) -> ConnectorRecord:
        with self._session_factory() as session:
            row = session.execute(
                select(connectors_table).where(connectors_table.c.id == connector_id)
            ).mappings().first()
            if row is None:
                raise ValueError(f"Connector not found: {connector_id}")
            credential_row = session.execute(
                select(connector_credentials_table)
                .where(connector_credentials_table.c.connector_id == connector_id)
                .order_by(connector_credentials_table.c.created_at.desc())
                .limit(1)
            ).mappings().first()
            return ConnectorRecord(
                id=row["id"],
                connector_type=row["connector_type"],
                name=row["name"],
                status=row["status"],
                config_json=dict(row["config_json"] or {}),
                credential_auth_kind=None if credential_row is None else credential_row["auth_kind"],
                credential_env_ref=None if credential_row is None else credential_row["env_ref"],
                credential_value=None if credential_row is None else credential_row.get("value"),
            )

    def get_embedding_settings_value_json(self) -> dict[str, object] | None:
        with self._session_factory() as session:
            row = session.execute(
                select(app_settings_table.c.value_json)
                .where(app_settings_table.c.setting_key == "embedding.runtime_config.v1")
                .limit(1)
            ).mappings().first()
            if row is None or not isinstance(row["value_json"], dict):
                return None
            return dict(row["value_json"])

    def upsert_source_document(
        self,
        *,
        connector_id: uuid.UUID,
        document: NormalizedSourceDocument,
        checksum: str,
        merge_metadata: _MergeMetadataCallable | None = None,
    ) -> PersistedSourceDocument:
        now = _utcnow()
        with self._session_factory.begin() as session:
            existing_row = session.execute(
                select(source_documents_table.c.id, source_documents_table.c.metadata_json)
                .where(
                    source_documents_table.c.connector_id == connector_id,
                    source_documents_table.c.external_id == document.external_id,
                )
                .limit(1)
            ).mappings().first()
            if merge_metadata is not None:
                metadata_json = merge_metadata(
                    existing_metadata=dict(existing_row["metadata_json"] or {}) if existing_row is not None else None,
                    next_metadata=document.metadata,
                )
            else:
                metadata_json = document.metadata
            statement = (
                pg_insert(source_documents_table)
                .values(
                    id=uuid.uuid4(),
                    connector_id=connector_id,
                    external_id=document.external_id,
                    title=document.title,
                    source_url=document.source_url,
                    mime_type=document.mime_type,
                    checksum=checksum,
                    status="active",
                    metadata_json=metadata_json,
                    source_updated_at=document.updated_at,
                    last_indexed_at=now,
                    created_at=now,
                    updated_at=now,
                )
                .on_conflict_do_update(
                    index_elements=[source_documents_table.c.connector_id, source_documents_table.c.external_id],
                    set_={
                        "title": document.title,
                        "source_url": document.source_url,
                        "mime_type": document.mime_type,
                        "checksum": checksum,
                        "status": "active",
                        "metadata_json": metadata_json,
                        "source_updated_at": document.updated_at,
                        "last_indexed_at": now,
                        "updated_at": now,
                    },
                )
                .returning(
                    source_documents_table.c.id,
                    source_documents_table.c.connector_id,
                    source_documents_table.c.external_id,
                    source_documents_table.c.title,
                    source_documents_table.c.source_url,
                    source_documents_table.c.mime_type,
                    source_documents_table.c.metadata_json,
                )
            )
            row = session.execute(statement).mappings().one()
            return PersistedSourceDocument(
                id=row["id"],
                connector_id=row["connector_id"],
                external_id=row["external_id"],
                title=row["title"],
                status="active",
                source_url=row["source_url"],
                mime_type=row["mime_type"],
                metadata_json=dict(row["metadata_json"] or {}),
            )

    def replace_document_chunks(
        self,
        *,
        document_id: uuid.UUID,
        chunks: Iterable[ChunkCandidate],
    ) -> None:
        now = _utcnow()
        chunk_values = [
            {
                "id": uuid.uuid4(),
                "document_id": document_id,
                "chunk_index": chunk.chunk_index,
                "content": chunk.content,
                "content_hash": chunk.content_hash,
                "citation_text": chunk.citation_text,
                "embedding_model": chunk.embedding_model,
                "embedding": list(chunk.embedding) if chunk.embedding is not None else None,
                "metadata_json": chunk.metadata,
                "allowed_principal_ids": list(chunk.allowed_principal_ids),
                "created_at": now,
            }
            for chunk in chunks
        ]

        with self._session_factory.begin() as session:
            session.execute(
                delete(document_chunks_table).where(document_chunks_table.c.document_id == document_id)
            )
            if chunk_values:
                session.execute(document_chunks_table.insert(), chunk_values)

    def list_active_source_documents(
        self,
        *,
        connector_id: uuid.UUID,
        external_ids: Iterable[str] | None = None,
    ) -> list[SourceDocumentRow]:
        with self._session_factory.begin() as session:
            statement = (
                select(
                    source_documents_table.c.id,
                    source_documents_table.c.external_id,
                    source_documents_table.c.title,
                    source_documents_table.c.source_url,
                    source_documents_table.c.mime_type,
                    source_documents_table.c.metadata_json,
                )
                .where(
                    source_documents_table.c.connector_id == connector_id,
                    source_documents_table.c.status == "active",
                )
            )
            if external_ids is not None:
                target_ids = tuple(
                    external_id.strip()
                    for external_id in external_ids
                    if isinstance(external_id, str) and external_id.strip()
                )
                if target_ids:
                    statement = statement.where(source_documents_table.c.external_id.in_(target_ids))
            return [
                {
                    "id": row["id"],
                    "external_id": row["external_id"],
                    "title": row["title"],
                    "source_url": row["source_url"],
                    "mime_type": row["mime_type"],
                    "metadata_json": dict(row["metadata_json"] or {}),
                }
                for row in session.execute(statement).mappings().all()
            ]

    def update_source_document_metadata(
        self,
        *,
        document_id: uuid.UUID,
        metadata_json: dict[str, object],
    ) -> None:
        with self._session_factory.begin() as session:
            session.execute(
                update(source_documents_table)
                .where(source_documents_table.c.id == document_id)
                .values(
                    metadata_json=metadata_json,
                    updated_at=_utcnow(),
                )
            )

    def mark_missing_source_documents_deleted(
        self,
        *,
        connector_id: uuid.UUID,
        retained_external_ids: Iterable[str],
    ) -> tuple[PersistedSourceDocument, ...]:
        retained_ids = tuple(
            external_id.strip()
            for external_id in retained_external_ids
            if isinstance(external_id, str) and external_id.strip()
        )

        with self._session_factory.begin() as session:
            statement = select(
                source_documents_table.c.id,
                source_documents_table.c.external_id,
                source_documents_table.c.title,
                source_documents_table.c.source_url,
            ).where(
                source_documents_table.c.connector_id == connector_id,
                source_documents_table.c.status == "active",
            )
            if retained_ids:
                statement = statement.where(~source_documents_table.c.external_id.in_(retained_ids))

            rows = session.execute(statement).mappings().all()
            if not rows:
                return ()

            document_ids = [row["id"] for row in rows]
            session.execute(
                delete(document_chunks_table).where(document_chunks_table.c.document_id.in_(document_ids))
            )
            session.execute(
                update(source_documents_table)
                .where(source_documents_table.c.id.in_(document_ids))
                .values(
                    status="deleted",
                    updated_at=_utcnow(),
                )
            )
            return tuple(
                PersistedSourceDocument(
                    id=row["id"],
                    connector_id=connector_id,
                    external_id=row["external_id"],
                    title=row["title"],
                    status="deleted",
                    source_url=row["source_url"],
                    mime_type=None,
                )
                for row in rows
            )

    def mark_source_documents_deleted(
        self,
        *,
        connector_id: uuid.UUID,
        external_ids: Iterable[str],
    ) -> tuple[PersistedSourceDocument, ...]:
        target_external_ids = tuple(
            external_id.strip()
            for external_id in external_ids
            if isinstance(external_id, str) and external_id.strip()
        )
        if not target_external_ids:
            return ()

        with self._session_factory.begin() as session:
            rows = _coerce_source_document_rows(
                session.execute(
                    select(
                        source_documents_table.c.id,
                        source_documents_table.c.external_id,
                        source_documents_table.c.title,
                        source_documents_table.c.source_url,
                    ).where(
                        source_documents_table.c.connector_id == connector_id,
                        source_documents_table.c.status == "active",
                        source_documents_table.c.external_id.in_(target_external_ids),
                    )
                )
                .mappings()
                .all()
            )
            if not rows:
                return ()

            document_ids = [row["id"] for row in rows]
            session.execute(
                delete(document_chunks_table).where(document_chunks_table.c.document_id.in_(document_ids))
            )
            session.execute(
                update(source_documents_table)
                .where(source_documents_table.c.id.in_(document_ids))
                .values(
                    status="deleted",
                    updated_at=_utcnow(),
                )
            )
            return tuple(
                PersistedSourceDocument(
                    id=row["id"],
                    connector_id=connector_id,
                    external_id=row["external_id"],
                    title=row["title"],
                    status="deleted",
                    source_url=row["source_url"],
                    mime_type=None,
                )
                for row in rows
            )

    def mark_source_documents_deleted_by_mime_type(
        self,
        *,
        connector_id: uuid.UUID,
        mime_types: Iterable[str],
    ) -> tuple[PersistedSourceDocument, ...]:
        target_mime_types = tuple(
            mime_type.strip()
            for mime_type in mime_types
            if isinstance(mime_type, str) and mime_type.strip()
        )
        if not target_mime_types:
            return ()

        with self._session_factory.begin() as session:
            rows = session.execute(
                select(
                    source_documents_table.c.id,
                    source_documents_table.c.external_id,
                    source_documents_table.c.title,
                    source_documents_table.c.source_url,
                    source_documents_table.c.mime_type,
                )
                .where(
                    source_documents_table.c.connector_id == connector_id,
                    source_documents_table.c.status == "active",
                    source_documents_table.c.mime_type.in_(target_mime_types),
                )
            ).mappings().all()
            if not rows:
                return ()

            document_ids = [row["id"] for row in rows]
            session.execute(
                delete(document_chunks_table).where(document_chunks_table.c.document_id.in_(document_ids))
            )
            session.execute(
                update(source_documents_table)
                .where(source_documents_table.c.id.in_(document_ids))
                .values(
                    status="deleted",
                    updated_at=_utcnow(),
                )
            )
            return tuple(
                PersistedSourceDocument(
                    id=row["id"],
                    connector_id=connector_id,
                    external_id=row["external_id"],
                    title=row["title"],
                    status="deleted",
                    source_url=row["source_url"],
                    mime_type=row["mime_type"],
                )
                for row in rows
            )

    def update_connector_status(
        self,
        *,
        connector_id: uuid.UUID,
        status: str,
    ) -> None:
        with self._session_factory.begin() as session:
            session.execute(
                update(connectors_table)
                .where(connectors_table.c.id == connector_id)
                .values(status=status, updated_at=_utcnow())
            )

    def rotate_connector_credential(
        self,
        *,
        connector_id: uuid.UUID,
        credential_value: str,
    ) -> None:
        with self._session_factory.begin() as session:
            session.execute(
                update(connector_credentials_table)
                .where(connector_credentials_table.c.connector_id == connector_id)
                .values(env_ref=None, value=credential_value, rotated_at=_utcnow())
            )

    def update_connector_sync_state(
        self,
        *,
        connector_id: uuid.UUID,
        cursor_token: str | None,
        metadata_json: dict[str, object],
    ) -> None:
        with self._session_factory.begin() as session:
            current_row = session.execute(
                select(connectors_table.c.config_json).where(connectors_table.c.id == connector_id)
            ).mappings().first()
            if current_row is None:
                raise ValueError(f"Connector not found: {connector_id}")

            config_json = dict(current_row["config_json"] or {})
            sync_state = dict(config_json.get("sync_state") or {})
            sync_state.update(metadata_json)
            sync_state["cursor_token"] = cursor_token
            config_json["sync_state"] = sync_state

            session.execute(
                update(connectors_table)
                .where(connectors_table.c.id == connector_id)
                .values(config_json=config_json, updated_at=_utcnow())
            )

    def finalize_job(
        self,
        *,
        job_id: uuid.UUID,
        status: str,
        stats_json: dict[str, object],
        error_message: str | None = None,
    ) -> None:
        with self._session_factory.begin() as session:
            session.execute(
                update(sync_jobs_table)
                .where(sync_jobs_table.c.id == job_id)
                .values(
                    status=status,
                    stats_json=stats_json,
                    error_message=error_message,
                    finished_at=_utcnow(),
                )
            )

    def record_audit_event(
        self,
        *,
        event_name: str,
        severity: str,
        target_type: str,
        target_id: str,
        metadata_json: dict[str, object],
        actor_type: str = "service",
        actor_id: str = "worker",
        request_id: str | None = None,
    ) -> None:
        with self._session_factory.begin() as session:
            session.execute(
                audit_events_table.insert().values(
                    id=uuid.uuid4(),
                    event_name=event_name,
                    actor_type=actor_type,
                    actor_id=actor_id,
                    severity=severity,
                    request_id=request_id,
                    target_type=target_type,
                    target_id=target_id,
                    metadata_json=metadata_json,
                    created_at=_utcnow(),
                )
            )


def _coerce_source_document_rows(rows: Sequence[RowMapping]) -> list[SourceDocumentRow]:
    typed_rows: list[SourceDocumentRow] = []
    for row in rows:
        row_id = row.get("id")
        external_id = row.get("external_id")
        title = row.get("title")
        source_url = row.get("source_url")
        mime_type = row.get("mime_type")
        metadata_json = _coerce_metadata_json(row.get("metadata_json"))
        if not isinstance(row_id, uuid.UUID):
            continue
        if not isinstance(external_id, str) or not isinstance(title, str):
            continue
        if source_url is not None and not isinstance(source_url, str):
            source_url = None
        if mime_type is not None and not isinstance(mime_type, str):
            mime_type = None
        typed_rows.append(
            SourceDocumentRow(
                id=row_id,
                external_id=external_id,
                title=title,
                source_url=source_url,
                mime_type=mime_type,
                metadata_json=metadata_json,
            )
        )
    return typed_rows


def _coerce_metadata_json(value: object) -> dict[str, object] | None:
    if not isinstance(value, dict):
        return None
    metadata: dict[str, object] = {}
    for key, item in value.items():
        if isinstance(key, str):
            metadata[key] = item
    return metadata
