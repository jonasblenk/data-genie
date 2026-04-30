from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import cast
import uuid

from app.ingestion import ChunkCandidate
from app.normalizers import NormalizedSourceDocument
from app.repository import ConnectorRecord, PersistedSourceDocument, SourceDocumentRow, SyncJobRecord, SyncRepository
from data_genie_shared.parsing import coerce_datetime as _coerce_datetime, utcnow as _utcnow


@dataclass
class InMemorySyncRepository(SyncRepository):
    connectors: dict[uuid.UUID, ConnectorRecord] = field(default_factory=dict)
    jobs: list[SyncJobRecord] = field(default_factory=list)
    source_documents: dict[tuple[uuid.UUID, str], PersistedSourceDocument] = field(default_factory=dict)
    document_chunks: dict[uuid.UUID, list[ChunkCandidate]] = field(default_factory=dict)
    audit_events: list[dict[str, object]] = field(default_factory=list)
    embedding_settings_value_json: dict[str, object] | None = None

    def claim_next_queued_job(self) -> SyncJobRecord | None:
        for index, job in enumerate(self.jobs):
            if job.status == "queued":
                claimed = SyncJobRecord(
                    id=job.id,
                    connector_id=job.connector_id,
                    status="running",
                    cursor_token=job.cursor_token,
                    stats_json={**job.stats_json, "claimed_at": _utcnow().isoformat()},
                    triggered_by_user_id=job.triggered_by_user_id,
                )
                self.jobs[index] = claimed
                return claimed
        return None

    def get_job(self, job_id: uuid.UUID) -> SyncJobRecord | None:
        for job in self.jobs:
            if job.id == job_id:
                return job
        return None

    def requeue_stale_running_jobs(self, *, older_than_minutes: int) -> list[str]:
        cutoff = _utcnow() - timedelta(minutes=max(older_than_minutes, 1))
        requeued_job_ids: list[str] = []
        for index, job in enumerate(self.jobs):
            if job.status != "running":
                continue
            activity_at = _coerce_datetime(job.stats_json.get("last_progress_at")) or _coerce_datetime(
                job.stats_json.get("claimed_at")
            )
            if activity_at is None or activity_at > cutoff:
                continue
            self.jobs[index] = SyncJobRecord(
                id=job.id,
                connector_id=job.connector_id,
                status="queued",
                cursor_token=job.cursor_token,
                stats_json={
                    **job.stats_json,
                    "requeued_at": _utcnow().isoformat(),
                    "requeue_reason": "stale_running_timeout",
                },
                triggered_by_user_id=job.triggered_by_user_id,
            )
            requeued_job_ids.append(str(job.id))
        return requeued_job_ids

    def update_job_progress(
        self,
        *,
        job_id: uuid.UUID,
        stats_json: dict[str, object],
    ) -> None:
        for index, job in enumerate(self.jobs):
            if job.id == job_id:
                self.jobs[index] = SyncJobRecord(
                    id=job.id,
                    connector_id=job.connector_id,
                    status=job.status,
                    cursor_token=job.cursor_token,
                    stats_json={**job.stats_json, **stats_json},
                    triggered_by_user_id=job.triggered_by_user_id,
                )
                return
        raise ValueError(f"Sync job not found: {job_id}")

    def get_connector(self, connector_id: uuid.UUID) -> ConnectorRecord:
        return self.connectors[connector_id]

    def get_embedding_settings_value_json(self) -> dict[str, object] | None:
        if self.embedding_settings_value_json is None:
            return None
        return dict(self.embedding_settings_value_json)

    def upsert_source_document(
        self,
        *,
        connector_id: uuid.UUID,
        document: NormalizedSourceDocument,
        checksum: str,
        merge_metadata: Callable[..., dict[str, object]] | None = None,
    ) -> PersistedSourceDocument:
        key = (connector_id, document.external_id)
        existing = self.source_documents.get(key)
        if merge_metadata is not None and existing is not None:
            metadata_json = merge_metadata(
                existing_metadata=dict(existing.metadata_json or {}),
                next_metadata=dict(document.metadata),
            )
        else:
            metadata_json = dict(document.metadata)
        persisted = PersistedSourceDocument(
            id=existing.id if existing else uuid.uuid4(),
            connector_id=connector_id,
            external_id=document.external_id,
            title=document.title,
            status="active",
            source_url=document.source_url,
            mime_type=document.mime_type,
            metadata_json=metadata_json,
        )
        self.source_documents[key] = persisted
        return persisted

    def replace_document_chunks(
        self,
        *,
        document_id: uuid.UUID,
        chunks: Iterable[ChunkCandidate],
    ) -> None:
        self.document_chunks[document_id] = list(chunks)

    def mark_missing_source_documents_deleted(
        self,
        *,
        connector_id: uuid.UUID,
        retained_external_ids: Iterable[str],
    ) -> tuple[PersistedSourceDocument, ...]:
        retained_ids = {
            external_id.strip()
            for external_id in retained_external_ids
            if isinstance(external_id, str) and external_id.strip()
        }
        deleted_documents: list[PersistedSourceDocument] = []

        for key, document in list(self.source_documents.items()):
            if document.connector_id != connector_id or document.status != "active":
                continue
            if document.external_id in retained_ids:
                continue

            self.source_documents[key] = PersistedSourceDocument(
                id=document.id,
                connector_id=document.connector_id,
                external_id=document.external_id,
                title=document.title,
                status="deleted",
                source_url=document.source_url,
                mime_type=document.mime_type,
            )
            self.document_chunks.pop(document.id, None)
            deleted_documents.append(self.source_documents[key])

        return tuple(deleted_documents)

    def mark_source_documents_deleted(
        self,
        *,
        connector_id: uuid.UUID,
        external_ids: Iterable[str],
    ) -> tuple[PersistedSourceDocument, ...]:
        target_ids = {
            external_id.strip()
            for external_id in external_ids
            if isinstance(external_id, str) and external_id.strip()
        }
        if not target_ids:
            return ()

        deleted_documents: list[PersistedSourceDocument] = []

        for key, document in list(self.source_documents.items()):
            if document.connector_id != connector_id or document.status != "active":
                continue
            if document.external_id not in target_ids:
                continue

            self.source_documents[key] = PersistedSourceDocument(
                id=document.id,
                connector_id=document.connector_id,
                external_id=document.external_id,
                title=document.title,
                status="deleted",
                source_url=document.source_url,
                mime_type=document.mime_type,
            )
            self.document_chunks.pop(document.id, None)
            deleted_documents.append(self.source_documents[key])

        return tuple(deleted_documents)

    def mark_source_documents_deleted_by_mime_type(
        self,
        *,
        connector_id: uuid.UUID,
        mime_types: Iterable[str],
    ) -> tuple[PersistedSourceDocument, ...]:
        target_mime_types = {
            mime_type.strip()
            for mime_type in mime_types
            if isinstance(mime_type, str) and mime_type.strip()
        }
        if not target_mime_types:
            return ()

        deleted_documents: list[PersistedSourceDocument] = []

        for key, document in list(self.source_documents.items()):
            if document.connector_id != connector_id or document.status != "active":
                continue
            if document.mime_type not in target_mime_types:
                continue

            self.source_documents[key] = PersistedSourceDocument(
                id=document.id,
                connector_id=document.connector_id,
                external_id=document.external_id,
                title=document.title,
                status="deleted",
                source_url=document.source_url,
                mime_type=document.mime_type,
            )
            self.document_chunks.pop(document.id, None)
            deleted_documents.append(self.source_documents[key])

        return tuple(deleted_documents)

    def list_active_source_documents(
        self,
        *,
        connector_id: uuid.UUID,
        external_ids: Iterable[str] | None = None,
    ) -> list[SourceDocumentRow]:
        results: list[SourceDocumentRow] = []
        target_ids = None
        if external_ids is not None:
            target_ids = {
                external_id.strip()
                for external_id in external_ids
                if isinstance(external_id, str) and external_id.strip()
            }
        for document in self.source_documents.values():
            if document.connector_id != connector_id or document.status != "active":
                continue
            if target_ids is not None and document.external_id not in target_ids:
                continue
            results.append(
                {
                    "id": document.id,
                    "external_id": document.external_id,
                    "title": document.title,
                    "source_url": document.source_url,
                    "mime_type": document.mime_type,
                    "metadata_json": dict(document.metadata_json or {}),
                }
            )
        return results

    def update_source_document_metadata(
        self,
        *,
        document_id: uuid.UUID,
        metadata_json: dict[str, object],
    ) -> None:
        for key, document in self.source_documents.items():
            if document.id == document_id:
                self.source_documents[key] = PersistedSourceDocument(
                    id=document.id,
                    connector_id=document.connector_id,
                    external_id=document.external_id,
                    title=document.title,
                    status=document.status,
                    source_url=document.source_url,
                    mime_type=document.mime_type,
                    metadata_json=dict(metadata_json),
                )
                return

    def update_connector_status(
        self,
        *,
        connector_id: uuid.UUID,
        status: str,
    ) -> None:
        connector = self.connectors[connector_id]
        self.connectors[connector_id] = ConnectorRecord(
            id=connector.id,
            connector_type=connector.connector_type,
            name=connector.name,
            status=status,
            config_json=connector.config_json,
            credential_auth_kind=connector.credential_auth_kind,
            credential_secret_ref=connector.credential_secret_ref,
            credential_stored_value=connector.credential_stored_value,
        )

    def rotate_connector_credential(
        self,
        *,
        connector_id: uuid.UUID,
        credential_value: str,
    ) -> None:
        connector = self.connectors[connector_id]
        self.connectors[connector_id] = ConnectorRecord(
            id=connector.id,
            connector_type=connector.connector_type,
            name=connector.name,
            status=connector.status,
            config_json=connector.config_json,
            credential_auth_kind=connector.credential_auth_kind,
            credential_secret_ref=None,
            credential_stored_value=credential_value,
        )

    def update_connector_sync_state(
        self,
        *,
        connector_id: uuid.UUID,
        cursor_token: str | None,
        metadata_json: dict[str, object],
    ) -> None:
        connector = self.connectors[connector_id]
        sync_state = cast(dict[str, object], connector.config_json.get("sync_state") or {})
        sync_state = dict(sync_state)
        sync_state.update(metadata_json)
        sync_state["cursor_token"] = cursor_token
        self.connectors[connector_id] = ConnectorRecord(
            id=connector.id,
            connector_type=connector.connector_type,
            name=connector.name,
            status=connector.status,
            config_json={**connector.config_json, "sync_state": sync_state},
            credential_auth_kind=connector.credential_auth_kind,
            credential_secret_ref=connector.credential_secret_ref,
            credential_stored_value=connector.credential_stored_value,
        )

    def finalize_job(
        self,
        *,
        job_id: uuid.UUID,
        status: str,
        stats_json: dict[str, object],
        error_message: str | None = None,
    ) -> None:
        for index, job in enumerate(self.jobs):
            if job.id == job_id:
                self.jobs[index] = SyncJobRecord(
                    id=job.id,
                    connector_id=job.connector_id,
                    status=status,
                    cursor_token=job.cursor_token,
                    stats_json=stats_json,
                    triggered_by_user_id=job.triggered_by_user_id,
                )
                return
        raise ValueError(f"Sync job not found: {job_id}")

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
        self.audit_events.append(
            {
                "event_name": event_name,
                "severity": severity,
                "target_type": target_type,
                "target_id": target_id,
                "metadata_json": metadata_json,
                "actor_type": actor_type,
                "actor_id": actor_id,
                "request_id": request_id,
            }
        )






