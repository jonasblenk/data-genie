from __future__ import annotations
from data_genie_plugin_base import ConnectorType
# pyright: reportArgumentType=false, reportAttributeAccessIssue=false, reportIndexIssue=false

from dataclasses import replace
import json
from threading import Lock
from typing import cast
import uuid

from app.embeddings import DeterministicEmbeddingProvider, EMBEDDING_VECTOR_DIMENSIONS
from app.fetchers import ConnectorFetcher, DefaultConnectorFetcher, FetchResult, HttpResponse
from app.normalizers import NormalizedSourceDocument
from app.processor import SyncProcessor as WorkerSyncProcessor
from app.repository import ConnectorRecord, PersistedSourceDocument, SyncJobRecord
from app.secrets import StaticSecretResolver
from tests.in_memory_repository import InMemorySyncRepository
from tests.factories import (
    adf_doc,
    build_google_drive_connector,
    build_in_memory_repository,
    build_jira_connector,
    build_sync_job,
    drive_folder,
    drive_name,
    drive_permission,
    drive_permissions,
    jira_project_permission,
    jira_project_permissions,
    jira_user,
    jira_user_list,
)
from tests.transport import (
    BodyAwareSequenceTransport as SequenceTransport,
    json_response,
)


def job_stats(job: SyncJobRecord) -> dict[str, object]:
    return cast(dict[str, object], job.stats_json)


def connector_sync_state(connector: ConnectorRecord) -> dict[str, object]:
    return cast(dict[str, object], connector.config_json["sync_state"])


def make_normalized_document(
    *,
    connector_type: ConnectorType,
    external_id: str,
    title: str,
    source_url: str,
    mime_type: str,
    metadata: dict[str, object] | None = None,
) -> NormalizedSourceDocument:
    return NormalizedSourceDocument(
        connector_type=connector_type,
        external_id=external_id,
        title=title,
        text="",
        source_url=source_url,
        mime_type=mime_type,
        updated_at=None,
        allowed_principal_ids=(),
        metadata=metadata or {},
    )


class FakeConnectorFetcher(ConnectorFetcher):
    def __init__(
        self,
        result: FetchResult | None = None,
        *,
        results: list[FetchResult] | None = None,
        error: Exception | None = None,
        stream_results: bool = False,
    ) -> None:
        self.results = list(results) if results is not None else ([] if result is None else [result])
        self.error = error
        self.stream_results = stream_results
        self.calls: list[dict[str, object]] = []

    def fetch(
        self,
        connector: ConnectorRecord,
        *,
        cursor_token: str | None,
        cursor_state: dict[str, object] | None = None,
        batch_handler=None,
        progress_handler=None,
    ) -> FetchResult:
        self.calls.append(
            {
                "connector_id": connector.id,
                "connector_type": connector.connector_type,
                "connector_config_json": connector.config_json,
                "cursor_token": cursor_token,
                "cursor_state": cursor_state,
            }
        )
        if progress_handler is not None:
            progress_handler({"phase": "fetching", "message": "Fake fetcher started"})
        if self.error is not None:
            raise self.error
        assert self.results
        result = self.results.pop(0)
        if self.stream_results and batch_handler is not None and result.payloads:
            batch_handler(result.payloads, result.raw_documents)
            return replace(result, payloads=(), raw_documents={})
        return result


class FailingEmbeddingProvider:
    model_id = "text-embedding-3-small"

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        raise RuntimeError("simulated embedding outage")


def make_test_embedding_provider() -> DeterministicEmbeddingProvider:
    return DeterministicEmbeddingProvider(dimensions=EMBEDDING_VECTOR_DIMENSIONS)


def SyncProcessor(
    repository,
    *,
    fetcher=None,
    embedding_provider=None,
):
    return WorkerSyncProcessor(
        repository,
        fetcher=fetcher,
        embedding_provider=embedding_provider or make_test_embedding_provider(),
    )





def test_process_next_job_persists_documents_chunks_and_sync_cursor() -> None:
    connector_id = uuid.uuid4()
    job_id = uuid.uuid4()
    connector = build_jira_connector(
        connector_id=connector_id,
        status="pending",
        extra_config={
            "default_allowed_principal_ids": ["group:platform"],
            "sync_state": {
                "cursor_token": "2026-03-18T00:00:00Z",
                "source_cursor": {
                    "kind": "jira.issue_search_cursor",
                    "updated_after": "2026-03-18T00:00:00Z",
                    "last_issue_id": "10001",
                    "last_issue_key": "PLAT-16",
                    "project_keys": ["PLAT"],
                    "cursor_strategy": "updated_then_issue_id",
                    "deletion_strategy": "periodic_full_reconcile",
                    "last_reconciled_at": "2026-03-19T00:00:00+00:00",
                },
            },
        },
    )
    repository = build_in_memory_repository(
        connector=connector,
        jobs=[
            build_sync_job(
                connector_id=connector_id,
                job_id=job_id,
                stats_json={"trigger": "manual"},
            )
        ],
    )
    fetcher = FakeConnectorFetcher(
        FetchResult(
            connector_type="jira",
            payloads=(
                {
                    "key": "PLAT-17",
                    "summary": "Implement sync worker",
                    "description": "Persist normalized documents and chunk candidates.",
                    "allowed_principal_ids": ["group:platform", "alex@example.com"],
                    "comments": [{"author": "Alex", "body": "Ship it this sprint."}],
                    "updated_at": "2026-03-19T12:00:00Z",
                },
            ),
            raw_documents={
                "jira:PLAT-17": {
                    "key": "PLAT-17",
                    "fields": {"summary": "Implement sync worker"},
                }
            },
            next_cursor="2026-03-19T12:00:00Z",
            next_cursor_state={
                "kind": "jira.issue_search_cursor",
                "updated_after": "2026-03-19T12:00:00Z",
                "last_issue_id": "10002",
                "last_issue_key": "PLAT-17",
                "project_keys": ["PLAT"],
                "cursor_strategy": "updated_then_issue_id",
                "deletion_strategy": "periodic_full_reconcile",
                "deletion_reconcile_interval_hours": 24,
                "last_reconciled_at": "2026-03-19T00:00:00+00:00",
            },
            is_complete_snapshot=False,
            stats={"fetched_count": 1, "cursor_source": "jira_issue_search"},
        )
    )
    summary = SyncProcessor(repository, fetcher=fetcher).process_next_job()

    assert summary is not None
    assert summary.status == "succeeded"
    assert summary.document_count == 1
    assert summary.chunk_count >= 1
    assert fetcher.calls[0]["cursor_token"] is None
    assert fetcher.calls[0]["cursor_state"] == {
        "kind": "jira.issue_search_cursor",
        "updated_after": "2026-03-18T00:00:00Z",
        "last_issue_id": "10001",
        "last_issue_key": "PLAT-16",
        "project_keys": ["PLAT"],
        "cursor_strategy": "updated_then_issue_id",
        "deletion_strategy": "periodic_full_reconcile",
        "last_reconciled_at": "2026-03-19T00:00:00+00:00",
    }
    assert repository.jobs[0].status == "succeeded"
    assert repository.jobs[0].stats_json["last_progress_at"]
    assert repository.jobs[0].stats_json["progress"]["phase"] == "completed"
    assert repository.jobs[0].stats_json["cursor_token_persisted"] == "2026-03-19T12:00:00Z"
    assert repository.jobs[0].stats_json["cursor_state_persisted"] == {
        "kind": "jira.issue_search_cursor",
        "updated_after": "2026-03-19T12:00:00Z",
        "last_issue_id": "10002",
        "last_issue_key": "PLAT-17",
        "project_keys": ["PLAT"],
        "cursor_strategy": "updated_then_issue_id",
        "deletion_strategy": "periodic_full_reconcile",
        "deletion_reconcile_interval_hours": 24,
        "last_reconciled_at": "2026-03-19T00:00:00+00:00",
    }
    assert repository.jobs[0].stats_json["timings_seconds"]["fetch"] >= 0
    assert repository.jobs[0].stats_json["timings_seconds"]["embedding"] >= 0
    assert repository.jobs[0].stats_json["timings_seconds"]["db_write"] >= 0
    assert repository.jobs[0].stats_json["bottleneck_stage"] in {
        "fetch",
        "normalize",
        "embedding",
        "db_write",
        "cleanup",
    }
    assert repository.jobs[0].stats_json["removed_document_count"] == 0
    assert repository.connectors[connector_id].status == "active"
    assert repository.connectors[connector_id].config_json["sync_state"]["cursor_token"] == "2026-03-19T12:00:00Z"
    assert repository.connectors[connector_id].config_json["sync_state"]["source_cursor"] == {
        "kind": "jira.issue_search_cursor",
        "updated_after": "2026-03-19T12:00:00Z",
        "last_issue_id": "10002",
        "last_issue_key": "PLAT-17",
        "project_keys": ["PLAT"],
        "cursor_strategy": "updated_then_issue_id",
        "deletion_strategy": "periodic_full_reconcile",
        "deletion_reconcile_interval_hours": 24,
        "last_reconciled_at": "2026-03-19T00:00:00+00:00",
    }
    assert repository.connectors[connector_id].config_json["sync_state"]["last_sync_mode"] == "incremental"
    assert repository.audit_events[0]["event_name"] == "sync.started"
    assert repository.audit_events[-1]["event_name"] == "sync.completed"


def test_process_next_job_fails_when_embeddings_fail() -> None:
    connector_id = uuid.uuid4()
    job_id = uuid.uuid4()
    repository = build_in_memory_repository(
        connector=build_jira_connector(
            connector_id=connector_id,
            status="pending",
            extra_config={"default_allowed_principal_ids": ["group:platform"]},
        ),
        jobs=[
            build_sync_job(
                connector_id=connector_id,
                job_id=job_id,
                stats_json={"trigger": "manual"},
            )
        ],
    )
    fetcher = FakeConnectorFetcher(
        FetchResult(
            connector_type="jira",
            payloads=(
                {
                    "key": "PLAT-17",
                    "summary": "Implement sync worker",
                    "description": "Persist normalized documents and chunk candidates.",
                    "allowed_principal_ids": ["group:platform"],
                    "updated_at": "2026-03-19T12:00:00Z",
                },
            ),
            raw_documents={},
            next_cursor="2026-03-19T12:00:00Z",
            next_cursor_state=None,
            is_complete_snapshot=False,
            stats={"fetched_count": 1},
        )
    )

    summary = SyncProcessor(
        repository,
        fetcher=fetcher,
        embedding_provider=FailingEmbeddingProvider(),
    ).process_next_job()

    assert summary is not None
    assert summary.status == "failed"
    assert repository.jobs[0].status == "failed"
    assert repository.jobs[0].stats_json["progress"]["phase"] == "failed"
    assert "Embedding generation failed" in str(repository.jobs[0].stats_json["progress"]["message"])
    assert repository.connectors[connector_id].status == "error"
    assert repository.source_documents == {}
    assert repository.document_chunks == {}
    assert repository.audit_events[-1]["event_name"] == "sync.failed"
    assert "Embedding generation failed" in str(repository.audit_events[-1]["metadata_json"]["error"])


def test_process_next_job_persists_sanitized_google_drive_text() -> None:
    connector_id = uuid.uuid4()
    job_id = uuid.uuid4()
    repository = build_in_memory_repository(
        connector=build_google_drive_connector(
            connector_id=connector_id,
            name="Drive",
            status="pending",
        ),
        jobs=[
            build_sync_job(
                connector_id=connector_id,
                job_id=job_id,
                stats_json={"trigger": "manual"},
            )
        ],
    )
    fetcher = FakeConnectorFetcher(
        FetchResult(
            connector_type="google_drive",
            payloads=(
                {
                    "id": "file-001",
                    "name": "Platform\x00 handbook",
                    "text_content": "Authentication\x00 checks. " * 40,
                    "allowed_principal_ids": ["group:platform"],
                    "owners": ["Alex\x00 Example"],
                    "path": ["Shared\x00 Drives", "Platform"],
                    "mime_type": "text/plain",
                    "web_view_link": "https://drive.google.com/file-001",
                },
            ),
            raw_documents={},
            next_cursor="cursor-1",
            next_cursor_state={"kind": "google_drive.change_token", "token": "cursor-1"},
            is_complete_snapshot=False,
            stats={"fetched_count": 1},
        )
    )

    summary = SyncProcessor(repository, fetcher=fetcher).process_next_job()

    assert summary is not None
    assert summary.status == "succeeded"
    persisted_document = next(iter(repository.source_documents.values()))
    chunks = repository.document_chunks[persisted_document.id]
    assert "\x00" not in persisted_document.external_id
    assert "\x00" not in persisted_document.title
    assert chunks
    assert all("\x00" not in chunk.content for chunk in chunks)
    assert all("\x00" not in chunk.citation_text for chunk in chunks)


def test_process_next_job_skips_google_drive_folders_and_cleans_up_old_folder_documents() -> None:
    connector_id = uuid.uuid4()
    job_id = uuid.uuid4()
    old_folder_document_id = uuid.uuid4()
    repository = build_in_memory_repository(
        connector=build_google_drive_connector(
            connector_id=connector_id,
            name="Drive",
            status="pending",
        ),
        jobs=[
            build_sync_job(
                connector_id=connector_id,
                job_id=job_id,
                stats_json={"trigger": "manual"},
            )
        ],
        source_documents={
            (connector_id, "folder-001"): PersistedSourceDocument(
                id=old_folder_document_id,
                connector_id=connector_id,
                external_id="folder-001",
                title="Roadmaps",
                status="active",
                source_url="https://drive.google.com/drive/folders/folder-001",
                mime_type="application/vnd.google-apps.folder",
            )
        },
        document_chunks={
            old_folder_document_id: [],
        },
    )
    fetcher = FakeConnectorFetcher(
        FetchResult(
            connector_type="google_drive",
            payloads=(
                {
                    "id": "folder-001",
                    "name": "Roadmaps",
                    "allowed_principal_ids": ["group:platform"],
                    "owners": ["Alex Example"],
                    "path": ["Shared Drives", "Platform"],
                    "mime_type": "application/vnd.google-apps.folder",
                    "web_view_link": "https://drive.google.com/drive/folders/folder-001",
                },
                {
                    "id": "file-001",
                    "name": "Platform handbook",
                    "text_content": "Authentication checks. " * 20,
                    "allowed_principal_ids": ["group:platform"],
                    "owners": ["Alex Example"],
                    "path": ["Shared Drives", "Platform", "Roadmaps"],
                    "mime_type": "text/plain",
                    "web_view_link": "https://drive.google.com/file-001",
                },
            ),
            raw_documents={},
            next_cursor="cursor-1",
            next_cursor_state={"kind": "google_drive.change_token", "token": "cursor-1"},
            is_complete_snapshot=False,
            stats={"fetched_count": 2},
        )
    )

    summary = SyncProcessor(repository, fetcher=fetcher).process_next_job()

    assert summary is not None
    assert summary.status == "succeeded"
    assert summary.document_count == 1
    assert summary.chunk_count >= 1


def test_process_next_job_stops_when_cancel_requested_during_fetch() -> None:
    connector_id = uuid.uuid4()
    job_id = uuid.uuid4()
    repository = build_in_memory_repository(
        connector=build_jira_connector(
            connector_id=connector_id,
            extra_config={"default_allowed_principal_ids": ["group:platform"]},
        ),
        jobs=[
            build_sync_job(
                connector_id=connector_id,
                job_id=job_id,
                stats_json={"trigger": "manual"},
            )
        ],
    )

    class CancellingFetcher(ConnectorFetcher):
        def fetch(
            self,
            connector: ConnectorRecord,
            *,
            cursor_token: str | None,
            cursor_state: dict[str, object] | None = None,
            batch_handler=None,
            progress_handler=None,
        ) -> FetchResult:
            assert connector.id == connector_id
            repository.update_job_progress(
                job_id=job_id,
                stats_json={
                    "cancel_requested_at": "2026-04-02T10:00:00+00:00",
                    "cancel_requested_by": "admin@example.com",
                },
            )
            if progress_handler is not None:
                progress_handler({"phase": "fetching", "message": "Stop requested externally"})
            return FetchResult(
                connector_type="jira",
                payloads=(),
                raw_documents={},
                next_cursor=None,
                next_cursor_state=None,
                is_complete_snapshot=False,
                stats={},
            )

    summary = SyncProcessor(repository, fetcher=CancellingFetcher()).process_next_job()

    assert summary is not None
    assert summary.status == "cancelled"
    assert repository.jobs[0].status == "cancelled"
    assert repository.jobs[0].stats_json["cancel_requested_at"] == "2026-04-02T10:00:00+00:00"
    assert repository.jobs[0].stats_json["progress"]["phase"] == "cancelled"
    assert repository.audit_events[-1]["event_name"] == "sync.cancelled"


def test_process_next_job_full_sync_ignores_stored_cursor_state() -> None:
    connector_id = uuid.uuid4()
    job_id = uuid.uuid4()
    repository = build_in_memory_repository(
        connector=build_google_drive_connector(
            connector_id=connector_id,
            name="Docs Drive",
            auth_kind="service_account",
            secret_ref="env:DRIVE_SA_JSON",
            extra_config={
                "folder_ids": ["folder-123"],
                "sync_state": {
                    "cursor_token": "change-token-1",
                    "source_cursor": {
                        "kind": "google_drive.change_token",
                        "start_page_token": "change-token-1",
                        "folder_ids": ["folder-123"],
                    },
                },
            },
        ),
        jobs=[
            build_sync_job(
                connector_id=connector_id,
                job_id=job_id,
                stats_json={"trigger": "manual", "full_sync": True},
            )
        ],
    )
    fetcher = FakeConnectorFetcher(
        FetchResult(
            connector_type="google_drive",
            payloads=(),
            raw_documents={},
            next_cursor=None,
            next_cursor_state={
                "kind": "google_drive.change_token",
                "start_page_token": "fresh-token-1",
                "folder_ids": ["folder-123"],
            },
            is_complete_snapshot=True,
            stats={"fetched_count": 0, "cursor_strategy": "change_token"},
        )
    )

    summary = SyncProcessor(repository, fetcher=fetcher).process_next_job()

    assert summary is not None
    assert summary.status == "succeeded"
    assert fetcher.calls[0]["cursor_token"] is None
    assert fetcher.calls[0]["cursor_state"] is None
    assert repository.jobs[0].stats_json["full_sync"] is True
    assert repository.jobs[0].stats_json["cursor_state_used"] is None


def test_process_next_job_google_drive_folder_sync_scopes_fetch_without_mutating_global_sync_state() -> None:
    connector_id = uuid.uuid4()
    job_id = uuid.uuid4()
    repository = build_in_memory_repository(
        connector=build_google_drive_connector(
            connector_id=connector_id,
            name="Docs Drive",
            auth_kind="service_account",
            secret_ref="env:DRIVE_SA_JSON",
            extra_config={
                "folder_ids": ["folder-123", "folder-456"],
                "sync_state": {
                    "cursor_token": "change-token-1",
                    "source_cursor": {
                        "kind": "google_drive.change_token",
                        "start_page_token": "change-token-1",
                        "folder_ids": ["folder-123", "folder-456"],
                    },
                },
            },
        ),
        jobs=[
            build_sync_job(
                connector_id=connector_id,
                job_id=job_id,
                stats_json={
                    "trigger": "google_drive_folder_manual_sync",
                    "full_sync": False,
                    "target_folder_id": "folder-456",
                },
            )
        ],
        source_documents={
            (connector_id, "google_drive:file-keep"): PersistedSourceDocument(
                id=uuid.uuid4(),
                connector_id=connector_id,
                external_id="google_drive:file-keep",
                title="Keep me",
                status="active",
                source_url="https://drive.google.com/file/d/file-keep/view",
                mime_type="text/plain",
            )
        },
    )
    fetcher = FakeConnectorFetcher(
        FetchResult(
            connector_type="google_drive",
            payloads=(),
            raw_documents={},
            next_cursor="folder-token-1",
            next_cursor_state={
                "kind": "google_drive.change_token",
                "start_page_token": "folder-token-1",
                "folder_ids": ["folder-456"],
            },
            is_complete_snapshot=True,
            stats={"fetched_count": 0, "cursor_strategy": "listing"},
        )
    )

    summary = SyncProcessor(repository, fetcher=fetcher).process_next_job()

    assert summary is not None
    assert summary.status == "succeeded"
    assert fetcher.calls[0]["connector_config_json"]["folder_ids"] == ["folder-456"]
    assert fetcher.calls[0]["cursor_token"] is None
    assert fetcher.calls[0]["cursor_state"] is None
    assert repository.source_documents[(connector_id, "google_drive:file-keep")].status == "active"
    assert repository.connectors[connector_id].config_json["sync_state"]["cursor_token"] == "change-token-1"
    assert repository.connectors[connector_id].config_json["sync_state"]["source_cursor"] == {
        "kind": "google_drive.change_token",
        "start_page_token": "change-token-1",
        "folder_ids": ["folder-123", "folder-456"],
    }
    assert repository.connectors[connector_id].config_json["sync_state"]["google_drive"]["folder_cursors"]["folder-456"] == {
        "cursor_token": "folder-token-1",
        "source_cursor": {
            "kind": "google_drive.change_token",
            "start_page_token": "folder-token-1",
            "folder_ids": ["folder-456"],
        },
        "updated_at": repository.connectors[connector_id].config_json["sync_state"]["last_synced_at"],
        "last_sync_mode": "full_snapshot",
        "origin": "folder_sync",
        "status": "ready",
        "scope_version": 1,
    }
    assert repository.jobs[0].stats_json["cursor_token_persisted"] is None
    assert repository.jobs[0].stats_json["cursor_state_persisted"] is None
    assert repository.jobs[0].stats_json["scoped_sync"] is True


def test_process_next_job_google_drive_queue_sync_reuses_newest_folder_cursors() -> None:
    connector_id = uuid.uuid4()
    repository = build_in_memory_repository(
        connector=build_google_drive_connector(
            connector_id=connector_id,
            name="Docs Drive",
            auth_kind="service_account",
            secret_ref="env:DRIVE_SA_JSON",
            extra_config={
                "folder_ids": ["folder-123", "folder-456"],
                "sync_state": {
                    "cursor_token": "legacy-change-token",
                    "source_cursor": {
                        "kind": "google_drive.change_token",
                        "start_page_token": "legacy-change-token",
                        "folder_ids": ["folder-123", "folder-456"],
                    },
                },
            },
        ),
        jobs=[
            build_sync_job(
                connector_id=connector_id,
                stats_json={
                    "trigger": "google_drive_folder_manual_sync",
                    "full_sync": False,
                    "target_folder_id": "folder-123",
                },
            ),
            build_sync_job(
                connector_id=connector_id,
                stats_json={
                    "trigger": "google_drive_folder_manual_sync",
                    "full_sync": False,
                    "target_folder_id": "folder-456",
                },
            ),
            build_sync_job(
                connector_id=connector_id,
                stats_json={"trigger": "manual", "full_sync": False},
            ),
        ],
    )
    fetcher = FakeConnectorFetcher(
        results=[
            FetchResult(
                connector_type="google_drive",
                payloads=(),
                raw_documents={},
                next_cursor="folder-token-123",
                next_cursor_state={
                    "kind": "google_drive.change_token",
                    "start_page_token": "folder-token-123",
                    "folder_ids": ["folder-123"],
                },
                is_complete_snapshot=False,
                stats={"fetched_count": 0, "cursor_strategy": "change_token"},
            ),
            FetchResult(
                connector_type="google_drive",
                payloads=(),
                raw_documents={},
                next_cursor="folder-token-456",
                next_cursor_state={
                    "kind": "google_drive.change_token",
                    "start_page_token": "folder-token-456",
                    "folder_ids": ["folder-456"],
                },
                is_complete_snapshot=False,
                stats={"fetched_count": 0, "cursor_strategy": "change_token"},
            ),
            FetchResult(
                connector_type="google_drive",
                payloads=(),
                raw_documents={},
                next_cursor="folder-token-123-next",
                next_cursor_state={
                    "kind": "google_drive.change_token",
                    "start_page_token": "folder-token-123-next",
                    "folder_ids": ["folder-123"],
                },
                is_complete_snapshot=False,
                stats={"fetched_count": 0, "cursor_strategy": "change_token"},
            ),
            FetchResult(
                connector_type="google_drive",
                payloads=(),
                raw_documents={},
                next_cursor="folder-token-456-next",
                next_cursor_state={
                    "kind": "google_drive.change_token",
                    "start_page_token": "folder-token-456-next",
                    "folder_ids": ["folder-456"],
                },
                is_complete_snapshot=False,
                stats={"fetched_count": 0, "cursor_strategy": "change_token"},
            ),
        ]
    )
    processor = SyncProcessor(repository, fetcher=fetcher)

    first_summary = processor.process_next_job()
    second_summary = processor.process_next_job()
    third_summary = processor.process_next_job()

    assert first_summary is not None and first_summary.status == "succeeded"
    assert second_summary is not None and second_summary.status == "succeeded"
    assert third_summary is not None and third_summary.status == "succeeded"
    assert fetcher.calls[2]["connector_config_json"]["folder_ids"] == ["folder-123"]
    assert fetcher.calls[2]["cursor_token"] is None
    assert fetcher.calls[2]["cursor_state"] == {
        "kind": "google_drive.change_token",
        "start_page_token": "folder-token-123",
        "folder_ids": ["folder-123"],
    }
    assert fetcher.calls[3]["connector_config_json"]["folder_ids"] == ["folder-456"]
    assert fetcher.calls[3]["cursor_token"] is None
    assert fetcher.calls[3]["cursor_state"] == {
        "kind": "google_drive.change_token",
        "start_page_token": "folder-token-456",
        "folder_ids": ["folder-456"],
    }
    assert repository.jobs[2].stats_json["partition_runs"]["folder-123"]["cursor_state_used"] == {
        "kind": "google_drive.change_token",
        "start_page_token": "folder-token-123",
        "folder_ids": ["folder-123"],
    }
    assert repository.jobs[2].stats_json["partition_runs"]["folder-456"]["cursor_state_used"] == {
        "kind": "google_drive.change_token",
        "start_page_token": "folder-token-456",
        "folder_ids": ["folder-456"],
    }
    assert repository.connectors[connector_id].config_json["sync_state"]["google_drive"]["folder_cursors"]["folder-123"]["source_cursor"] == {
        "kind": "google_drive.change_token",
        "start_page_token": "folder-token-123-next",
        "folder_ids": ["folder-123"],
    }
    assert repository.connectors[connector_id].config_json["sync_state"]["google_drive"]["folder_cursors"]["folder-456"]["source_cursor"] == {
        "kind": "google_drive.change_token",
        "start_page_token": "folder-token-456-next",
        "folder_ids": ["folder-456"],
    }


def test_process_next_job_returns_none_when_queue_is_empty() -> None:
    repository = InMemorySyncRepository()

    summary = SyncProcessor(repository, fetcher=FakeConnectorFetcher(result=FetchResult(
        connector_type="jira",
        payloads=(),
        raw_documents={},
        next_cursor=None,
        next_cursor_state=None,
        is_complete_snapshot=False,
        stats={},
    ))).process_next_job()

    assert summary is None


def test_process_next_job_marks_fetch_failures_as_failed() -> None:
    connector_id = uuid.uuid4()
    job_id = uuid.uuid4()
    repository = build_in_memory_repository(
        connector=build_jira_connector(
            connector_id=connector_id,
            name="Broken Jira",
            status="pending",
        ),
        jobs=[
            build_sync_job(
                connector_id=connector_id,
                job_id=job_id,
            )
        ],
    )
    fetcher = FakeConnectorFetcher(error=ValueError("Missing Jira auth token."))

    summary = SyncProcessor(
        repository,
        fetcher=fetcher,
    ).process_next_job()

    assert summary is not None
    assert summary.status == "failed"
    assert repository.jobs[0].status == "failed"
    assert repository.connectors[connector_id].status == "error"
    assert repository.audit_events[-1]["event_name"] == "sync.failed"


def test_process_next_job_marks_missing_documents_deleted_for_full_snapshots() -> None:
    connector_id = uuid.uuid4()
    repository = build_in_memory_repository(
        connector=build_jira_connector(
            connector_id=connector_id,
            extra_config={"default_allowed_principal_ids": ["group:platform"]},
        ),
        jobs=[
            build_sync_job(
                connector_id=connector_id,
                stats_json={"trigger": "scheduled"},
            )
        ],
    )
    stale_document = repository.upsert_source_document(
        connector_id=connector_id,
        document=type(
            "Doc",
            (),
            {
                "external_id": "PLAT-1",
                "title": "Stale document",
                "source_url": "https://jira.example.com/browse/PLAT-1",
                "mime_type": "application/vnd.atlassian.jira.issue+json",
                "metadata": {},
                "updated_at": None,
            },
        )(),
        checksum="stale",
    )
    repository.replace_document_chunks(document_id=stale_document.id, chunks=[])
    fetcher = FakeConnectorFetcher(
        FetchResult(
            connector_type="jira",
            payloads=(
                {
                    "key": "PLAT-2",
                    "summary": "Current issue",
                    "description": "Current content",
                    "allowed_principal_ids": ["group:platform"],
                    "comments": [],
                },
            ),
            raw_documents={"jira:PLAT-2": {"key": "PLAT-2"}},
            next_cursor="2026-03-19T12:00:00Z",
            next_cursor_state={
                "kind": "jira.issue_search_cursor",
                "updated_after": "2026-03-19T12:00:00Z",
                "last_issue_id": "10002",
                "last_issue_key": "PLAT-2",
                "project_keys": ["PLAT"],
                "cursor_strategy": "updated_then_issue_id",
                "deletion_strategy": "periodic_full_reconcile",
                "deletion_reconcile_interval_hours": 24,
                "last_reconciled_at": "2026-03-20T00:00:00+00:00",
            },
            is_complete_snapshot=True,
            stats={"fetched_count": 1, "page_count": 1},
        )
    )

    summary = SyncProcessor(repository, fetcher=fetcher).process_next_job()

    assert summary is not None
    assert summary.status == "succeeded"
    assert repository.jobs[0].stats_json["removed_document_count"] == 1
    assert repository.connectors[connector_id].config_json["sync_state"]["removed_document_count"] == 1
    assert repository.connectors[connector_id].config_json["sync_state"]["last_sync_mode"] == "full_snapshot"
    assert repository.source_documents[(connector_id, "PLAT-1")].status == "deleted"
    assert stale_document.id not in repository.document_chunks
    assert repository.source_documents[(connector_id, "PLAT-2")].status == "active"


def test_process_next_job_applies_connector_chunking_config() -> None:
    connector_id = uuid.uuid4()
    job_id = uuid.uuid4()
    repository = build_in_memory_repository(
        connector=build_google_drive_connector(
            connector_id=connector_id,
            name="Drive",
            status="pending",
            extra_config={
                "chunking": {
                    "mime_type_overrides": {
                        "text/csv": {
                            "chunk_size": 40,
                            "chunk_overlap": 0,
                        }
                    }
                }
            },
        ),
        jobs=[
            build_sync_job(
                connector_id=connector_id,
                job_id=job_id,
                stats_json={"trigger": "manual"},
            )
        ],
    )
    fetcher = FakeConnectorFetcher(
        FetchResult(
            connector_type="google_drive",
            payloads=(
                {
                    "id": "file-001",
                    "name": "override.csv",
                    "text_content": "\n".join(
                        ["timestamp,value,status"]
                        + [f"2026-03-23T10:{index:02d}:00Z,{index},ok" for index in range(60)]
                    ),
                    "allowed_principal_ids": ["group:platform"],
                    "owners": ["Alex Example"],
                    "path": ["Shared Drives", "Platform"],
                    "mime_type": "text/csv",
                    "web_view_link": "https://drive.google.com/file-001",
                },
            ),
            raw_documents={},
            next_cursor="cursor-1",
            next_cursor_state={"kind": "google_drive.change_token", "token": "cursor-1"},
            is_complete_snapshot=False,
            stats={"fetched_count": 1},
        )
    )

    summary = SyncProcessor(repository, fetcher=fetcher).process_next_job()

    assert summary is not None
    assert summary.status == "succeeded"
    persisted_document = next(iter(repository.source_documents.values()))
    chunks = repository.document_chunks[persisted_document.id]
    assert len(chunks) > 5


def test_process_next_job_marks_explicitly_removed_documents_deleted_for_incremental_syncs() -> None:
    connector_id = uuid.uuid4()
    repository = build_in_memory_repository(
        connector=build_google_drive_connector(
            connector_id=connector_id,
            extra_config={
                "default_allowed_principal_ids": ["group:platform"],
                "sync_state": {
                    "cursor_token": "2026-03-18T00:00:00Z",
                    "source_cursor": {
                        "kind": "google_drive.change_token",
                        "start_page_token": "change-token-1",
                        "drive_id": "drive-001",
                        "folder_ids": [],
                    },
                },
            },
            secret_ref="env:DRIVE_TOKEN",
        ),
        jobs=[
            build_sync_job(
                connector_id=connector_id,
                stats_json={"trigger": "scheduled"},
            )
        ],
    )
    stale_document = repository.upsert_source_document(
        connector_id=connector_id,
        document=type(
            "Doc",
            (),
            {
                "external_id": "file-999",
                "title": "Removed document",
                "source_url": "https://drive.google.com/file-999",
                "mime_type": "application/vnd.google-apps.document",
                "metadata": {},
                "updated_at": None,
            },
        )(),
        checksum="stale",
    )
    repository.replace_document_chunks(document_id=stale_document.id, chunks=[])
    fetcher = FakeConnectorFetcher(
        FetchResult(
            connector_type="google_drive",
            payloads=(
                {
                    "id": "file-123",
                    "name": "Current doc",
                    "text_content": "Current content",
                    "allowed_principal_ids": ["group:platform"],
                    "owners": ["Alex Example"],
                    "path": ["Platform Shared Drive", "Roadmaps"],
                    "mime_type": "application/vnd.google-apps.document",
                    "web_view_link": "https://drive.google.com/file-123",
                },
            ),
            raw_documents={"google_drive:file-123": {"id": "file-123"}},
            next_cursor="2026-03-19T12:00:00Z",
            next_cursor_state={
                "kind": "google_drive.change_token",
                "start_page_token": "change-token-2",
                "drive_id": "drive-001",
                "folder_ids": [],
            },
            is_complete_snapshot=False,
            stats={"fetched_count": 1, "cursor_strategy": "change_token"},
            removed_external_ids=("file-999",),
        )
    )

    summary = SyncProcessor(repository, fetcher=fetcher).process_next_job()

    assert summary is not None
    assert summary.status == "succeeded"
    assert repository.jobs[0].stats_json["removed_document_count"] == 1
    assert repository.connectors[connector_id].config_json["sync_state"]["source_cursor"] == {
        "kind": "google_drive.change_token",
        "start_page_token": "change-token-2",
        "drive_id": "drive-001",
        "folder_ids": [],
    }
    assert repository.source_documents[(connector_id, "file-999")].status == "deleted"
    assert stale_document.id not in repository.document_chunks


def test_process_next_job_keeps_documents_when_google_drive_change_loses_parent_metadata() -> None:
    connector_id = uuid.uuid4()
    repository = InMemorySyncRepository(
        connectors={
            connector_id: ConnectorRecord(
                id=connector_id,
                connector_type="google_drive",
                name="Shared Drive Docs",
                status="active",
                config_json={
                    "drive_id": "drive-001",
                    "folder_ids": ["folder-123"],
                    "default_allowed_principal_ids": ["group:platform"],
                    "sync_state": {
                        "cursor_token": "change-token-1",
                        "source_cursor": {
                            "kind": "google_drive.change_token",
                            "start_page_token": "change-token-1",
                            "drive_id": "drive-001",
                            "folder_ids": ["folder-123"],
                        },
                    },
                },
                credential_auth_kind="oauth",
                credential_secret_ref="env:DRIVE_TOKEN",
            )
        },
        jobs=[
            SyncJobRecord(
                id=uuid.uuid4(),
                connector_id=connector_id,
                status="queued",
                cursor_token=None,
                stats_json={"trigger": "scheduled"},
            )
        ],
    )
    existing_document = repository.upsert_source_document(
        connector_id=connector_id,
        document=type(
            "Doc",
            (),
            {
                "external_id": "file-556",
                "title": "Existing doc",
                "source_url": "https://drive.google.com/file-556",
                "mime_type": "application/vnd.google-apps.document",
                "metadata": {},
                "updated_at": None,
            },
        )(),
        checksum="existing",
    )
    repository.replace_document_chunks(document_id=existing_document.id, chunks=[])
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver({"env:DRIVE_TOKEN": "drive-token"}),
        transport=SequenceTransport(
            {
                (
                    "GET",
                    "https://www.googleapis.com/drive/v3/changes",
                    (
                        ("driveId", "drive-001"),
                        (
                            "fields",
                            "changes(fileId,removed,file(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress))),nextPageToken,newStartPageToken",
                        ),
                        ("includeItemsFromAllDrives", "true"),
                        ("includeRemoved", "true"),
                        ("pageSize", 50),
                        ("pageToken", "change-token-1"),
                        ("restrictToMyDrive", "false"),
                        ("spaces", "drive"),
                        ("supportsAllDrives", "true"),
                    ),
                ): [
                    json_response(
                        {
                            "changes": [
                                {
                                    "fileId": "file-556",
                                    "removed": False,
                                    "file": {
                                        "id": "file-556",
                                        "name": "Parent metadata missing",
                                        "mimeType": "application/vnd.google-apps.document",
                                        "modifiedTime": "2026-03-20T09:00:00Z",
                                        "webViewLink": "https://drive.google.com/file-556",
                                        "driveId": "drive-001",
                                        "owners": [{"displayName": "Sam Example"}],
                                    },
                                }
                            ],
                            "newStartPageToken": "change-token-2",
                        }
                    )
                ],
                (
                    "GET",
                    "https://www.googleapis.com/drive/v3/drives/drive-001",
                    (("fields", "name"),),
                ): [json_response(drive_name())],
            }
        ),
    )

    summary = SyncProcessor(repository, fetcher=fetcher).process_next_job()

    assert summary is not None
    assert summary.status == "succeeded"
    assert summary.document_count == 0
    assert summary.chunk_count == 0
    assert repository.jobs[0].stats_json["removed_document_count"] == 0
    assert repository.jobs[0].stats_json["cursor_state_persisted"] == {
        "kind": "google_drive.change_token",
        "start_page_token": "change-token-2",
        "drive_id": "drive-001",
        "folder_ids": ["folder-123"],
    }
    assert repository.connectors[connector_id].config_json["sync_state"]["last_sync_mode"] == "incremental"
    assert repository.connectors[connector_id].config_json["sync_state"]["removed_document_count"] == 0
    assert repository.source_documents[(connector_id, "file-556")].status == "active"
    assert existing_document.id in repository.document_chunks


def test_process_next_job_handles_mixed_full_and_incremental_google_drive_runs() -> None:
    connector_id = uuid.uuid4()
    repository = InMemorySyncRepository(
        connectors={
            connector_id: ConnectorRecord(
                id=connector_id,
                connector_type="google_drive",
                name="Shared Drive Docs",
                status="pending",
                config_json={
                    "drive_id": "drive-001",
                    "default_allowed_principal_ids": ["group:platform"],
                },
                credential_auth_kind="oauth",
                credential_secret_ref="env:DRIVE_TOKEN",
            )
        },
        jobs=[
            SyncJobRecord(
                id=uuid.uuid4(),
                connector_id=connector_id,
                status="queued",
                cursor_token=None,
                stats_json={"trigger": "scheduled"},
            ),
            SyncJobRecord(
                id=uuid.uuid4(),
                connector_id=connector_id,
                status="queued",
                cursor_token=None,
                stats_json={"trigger": "scheduled"},
            ),
        ],
    )
    fetcher = FakeConnectorFetcher(
        results=[
            FetchResult(
                connector_type="google_drive",
                payloads=(
                    {
                        "id": "file-123",
                        "name": "Current doc",
                        "text_content": "Current content",
                        "allowed_principal_ids": ["group:platform"],
                        "owners": ["Alex Example"],
                        "path": ["Platform Shared Drive", "Roadmaps"],
                        "mime_type": "application/vnd.google-apps.document",
                        "web_view_link": "https://drive.google.com/file-123",
                    },
                    {
                        "id": "file-999",
                        "name": "Legacy doc",
                        "text_content": "Legacy content",
                        "allowed_principal_ids": ["group:platform"],
                        "owners": ["Sam Example"],
                        "path": ["Platform Shared Drive", "Roadmaps"],
                        "mime_type": "application/vnd.google-apps.document",
                        "web_view_link": "https://drive.google.com/file-999",
                    },
                ),
                raw_documents={
                    "google_drive:file-123": {"id": "file-123"},
                    "google_drive:file-999": {"id": "file-999"},
                },
                next_cursor="2026-03-19T10:00:00Z",
                next_cursor_state={
                    "kind": "google_drive.change_token",
                    "start_page_token": "change-token-1",
                    "drive_id": "drive-001",
                    "folder_ids": [],
                },
                is_complete_snapshot=True,
                stats={"fetched_count": 2, "cursor_strategy": "change_token_seed"},
            ),
            FetchResult(
                connector_type="google_drive",
                payloads=(
                    {
                        "id": "file-123",
                        "name": "Current doc",
                        "text_content": "Updated content",
                        "allowed_principal_ids": ["group:platform"],
                        "owners": ["Alex Example"],
                        "path": ["Platform Shared Drive", "Roadmaps"],
                        "mime_type": "application/vnd.google-apps.document",
                        "web_view_link": "https://drive.google.com/file-123",
                    },
                ),
                raw_documents={"google_drive:file-123": {"id": "file-123"}},
                next_cursor="2026-03-19T12:00:00Z",
                next_cursor_state={
                    "kind": "google_drive.change_token",
                    "start_page_token": "change-token-2",
                    "drive_id": "drive-001",
                    "folder_ids": [],
                },
                is_complete_snapshot=False,
                stats={"fetched_count": 1, "cursor_strategy": "change_token"},
                removed_external_ids=("file-999",),
            ),
        ]
    )
    processor = SyncProcessor(repository, fetcher=fetcher)

    first_summary = processor.process_next_job()

    assert first_summary is not None
    assert first_summary.status == "succeeded"
    assert repository.jobs[0].stats_json["removed_document_count"] == 0
    assert repository.connectors[connector_id].config_json["sync_state"]["last_sync_mode"] == "full_snapshot"
    assert repository.connectors[connector_id].config_json["sync_state"]["source_cursor"] == {
        "kind": "google_drive.change_token",
        "start_page_token": "change-token-1",
        "drive_id": "drive-001",
        "folder_ids": [],
    }
    assert repository.source_documents[(connector_id, "file-123")].status == "active"
    assert repository.source_documents[(connector_id, "file-999")].status == "active"

    second_summary = processor.process_next_job()

    assert second_summary is not None
    assert second_summary.status == "succeeded"
    assert fetcher.calls[1]["cursor_token"] is None
    assert fetcher.calls[1]["cursor_state"] == {
        "kind": "google_drive.change_token",
        "start_page_token": "change-token-1",
        "drive_id": "drive-001",
        "folder_ids": [],
    }
    assert repository.jobs[1].stats_json["removed_document_count"] == 1
    assert repository.connectors[connector_id].config_json["sync_state"]["cursor_token"] == "2026-03-19T12:00:00Z"
    assert repository.connectors[connector_id].config_json["sync_state"]["source_cursor"] == {
        "kind": "google_drive.change_token",
        "start_page_token": "change-token-2",
        "drive_id": "drive-001",
        "folder_ids": [],
    }
    assert repository.connectors[connector_id].config_json["sync_state"]["last_sync_mode"] == "incremental"
    assert repository.source_documents[(connector_id, "file-123")].status == "active"
    assert repository.source_documents[(connector_id, "file-999")].status == "deleted"


def test_process_next_job_persists_streamed_batches_without_buffering_full_payloads() -> None:
    connector_id = uuid.uuid4()
    job_id = uuid.uuid4()
    repository = InMemorySyncRepository(
        connectors={
            connector_id: ConnectorRecord(
                id=connector_id,
                connector_type="google_drive",
                name="Shared Drive Docs",
                status="pending",
                config_json={
                    "drive_id": "drive-001",
                    "default_allowed_principal_ids": ["group:platform"],
                },
                credential_auth_kind="oauth",
                credential_secret_ref="env:DRIVE_TOKEN",
            )
        },
        jobs=[
            SyncJobRecord(
                id=job_id,
                connector_id=connector_id,
                status="queued",
                cursor_token=None,
                stats_json={"trigger": "scheduled"},
            )
        ],
    )
    fetcher = FakeConnectorFetcher(
        result=FetchResult(
            connector_type="google_drive",
            payloads=(
                {
                    "id": "file-123",
                    "name": "Streamed doc",
                    "text_content": "Current content",
                    "allowed_principal_ids": ["group:platform"],
                    "owners": ["Alex Example"],
                    "path": ["Platform Shared Drive", "Roadmaps"],
                    "mime_type": "application/vnd.google-apps.document",
                    "web_view_link": "https://drive.google.com/file-123",
                },
            ),
            raw_documents={"google_drive:file-123": {"id": "file-123"}},
            next_cursor="2026-03-19T12:00:00Z",
            next_cursor_state={
                "kind": "google_drive.change_token",
                "start_page_token": "change-token-2",
                "drive_id": "drive-001",
                "folder_ids": [],
            },
            is_complete_snapshot=False,
            stats={"fetched_count": 1, "cursor_strategy": "change_token"},
        ),
        stream_results=True,
    )

    summary = SyncProcessor(repository, fetcher=fetcher).process_next_job()

    assert summary is not None
    assert summary.status == "succeeded"
    assert summary.document_count == 1
    assert repository.jobs[0].stats_json["processed_batch_count"] == 1
    assert repository.source_documents[(connector_id, "file-123")].status == "active"


def test_sync_processor_reuses_persisted_jira_issue_search_cursor_across_incremental_runs() -> None:
    connector_id = uuid.uuid4()
    repository = InMemorySyncRepository(
        connectors={
            connector_id: ConnectorRecord(
                id=connector_id,
                connector_type="jira",
                name="Platform Jira",
                status="active",
                config_json={
                    "base_url": "https://jira.example.com",
                    "project_keys": ["PLAT"],
                    "default_allowed_principal_ids": ["group:platform"],
                    "deletion_reconcile_interval_hours": 999999,
                    "sync_state": {
                        "cursor_token": "2026-03-18T00:00:00Z",
                        "source_cursor": {
                            "kind": "jira.issue_search_cursor",
                            "updated_after": "2026-03-18T00:00:00Z",
                            "last_issue_id": "10001",
                            "last_issue_key": "PLAT-1",
                            "project_keys": ["PLAT"],
                            "cursor_strategy": "updated_then_issue_id",
                            "deletion_strategy": "periodic_full_reconcile",
                            "last_reconciled_at": "2026-03-19T00:00:00+00:00",
                        },
                    },
                },
                credential_auth_kind="oauth",
                credential_secret_ref="env:JIRA_TOKEN",
            )
        },
        jobs=[
            SyncJobRecord(
                id=uuid.uuid4(),
                connector_id=connector_id,
                status="queued",
                cursor_token=None,
                stats_json={"trigger": "scheduled"},
            ),
            SyncJobRecord(
                id=uuid.uuid4(),
                connector_id=connector_id,
                status="queued",
                cursor_token=None,
                stats_json={"trigger": "scheduled"},
            ),
        ],
    )
    transport = SequenceTransport(
        {
            (
                "POST",
                "https://jira.example.com/rest/api/3/search/jql",
                (
                    ("fields", "summary,description,comment,labels,status,issuetype,project,updated,reporter,assignee,security"),
                    (
                        "jql",
                        'project in (PLAT) AND ((updated > "2026-03-18T00:00:00Z") OR (updated = "2026-03-18T00:00:00Z" AND id > 10001)) ORDER BY updated ASC, id ASC',
                    ),
                    ("maxResults", 50),
                ),
            ): [
                json_response(
                    {
                        "total": 1,
                        "issues": [
                            {
                                "id": "10002",
                                "key": "PLAT-2",
                                "fields": {
                                    "summary": "First incremental issue",
                                    "description": adf_doc("First incremental body."),
                                    "comment": {"comments": []},
                                    "labels": ["sync"],
                                    "status": {"name": "In Progress"},
                                    "issuetype": {"name": "Task"},
                                    "project": {"key": "PLAT"},
                                    "updated": "2026-03-19T12:00:00Z",
                                },
                            }
                        ],
                    }
                )
            ],
            (
                "POST",
                "https://jira.example.com/rest/api/3/search/jql",
                (
                    ("fields", "summary,description,comment,labels,status,issuetype,project,updated,reporter,assignee,security"),
                    (
                        "jql",
                        'project in (PLAT) AND ((updated > "2026-03-19T12:00:00Z") OR (updated = "2026-03-19T12:00:00Z" AND id > 10002)) ORDER BY updated ASC, id ASC',
                    ),
                    ("maxResults", 50),
                ),
            ): [
                json_response(
                    {
                        "total": 1,
                        "issues": [
                            {
                                "id": "10003",
                                "key": "PLAT-3",
                                "fields": {
                                    "summary": "Second incremental issue",
                                    "description": adf_doc("Second incremental body."),
                                    "comment": {"comments": []},
                                    "labels": ["sync"],
                                    "status": {"name": "In Review"},
                                    "issuetype": {"name": "Task"},
                                    "project": {"key": "PLAT"},
                                    "updated": "2026-03-19T13:00:00Z",
                                },
                            }
                        ],
                    }
                )
            ],
            (
                "GET",
                "https://jira.example.com/rest/api/3/project/PLAT/permissionscheme",
                (),
            ): [
                json_response({"id": 10000}),
                json_response({"id": 10000}),
            ],
            (
                "GET",
                "https://jira.example.com/rest/api/3/permissionscheme/10000/permission",
                (),
            ): [
                json_response(jira_project_permissions(jira_project_permission(holder_type="group", parameter="jira-software-users", value="group-123"))),
                json_response(jira_project_permissions(jira_project_permission(holder_type="group", parameter="jira-software-users", value="group-123"))),
            ],
            (
                "GET",
                "https://jira.example.com/rest/api/3/group/member",
                (
                    ("groupId", "group-123"),
                    ("includeInactiveUsers", False),
                    ("maxResults", 50),
                    ("startAt", 0),
                ),
            ): [
                json_response(jira_user_list(jira_user(account_id="acct-1", email_address="mia@example.com"))),
                json_response(jira_user_list(jira_user(account_id="acct-1", email_address="mia@example.com"))),
            ],
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=transport,
    )
    processor = SyncProcessor(repository, fetcher=fetcher)

    first_summary = processor.process_next_job()
    second_summary = processor.process_next_job()

    assert first_summary is not None
    assert second_summary is not None
    assert first_summary.status == "succeeded"
    assert second_summary.status == "succeeded"
    assert repository.jobs[0].stats_json["cursor_state_persisted"]["last_issue_key"] == "PLAT-2"
    assert repository.jobs[1].stats_json["cursor_state_used"]["last_issue_key"] == "PLAT-2"
    assert repository.jobs[1].stats_json["cursor_state_persisted"] == {
        "kind": "jira.issue_search_cursor",
        "updated_after": "2026-03-19T13:00:00Z",
        "last_issue_id": "10003",
        "last_issue_key": "PLAT-3",
        "project_keys": ["PLAT"],
        "cursor_strategy": "updated_then_issue_id",
        "deletion_strategy": "periodic_full_reconcile",
        "deletion_reconcile_interval_hours": 999999,
        "last_reconciled_at": "2026-03-19T00:00:00+00:00",
    }
    assert repository.connectors[connector_id].config_json["sync_state"]["source_cursor"]["last_issue_key"] == "PLAT-3"
    assert repository.connectors[connector_id].config_json["sync_state"]["source_cursor"]["cursor_strategy"] == "updated_then_issue_id"
    assert repository.connectors[connector_id].config_json["sync_state"]["source_cursor"]["deletion_strategy"] == "periodic_full_reconcile"
    assert repository.source_documents[(connector_id, "PLAT-2")].status == "active"
    assert repository.source_documents[(connector_id, "PLAT-3")].status == "active"
    search_calls = [call for call in transport.calls if call["url"] == "https://jira.example.com/rest/api/3/search/jql"]
    second_request_body = json.loads((search_calls[1]["body"] or b"{}").decode("utf-8"))
    assert "id > 10002" in str(second_request_body["jql"])


def test_sync_processor_hides_drive_documents_until_acl_evidence_recovers() -> None:
    connector_id = uuid.uuid4()
    existing_document_id = uuid.uuid4()
    repository = InMemorySyncRepository(
        connectors={
            connector_id: ConnectorRecord(
                id=connector_id,
                connector_type="google_drive",
                name="Shared Drive Docs",
                status="active",
                config_json={
                    "drive_id": "drive-001",
                    "folder_ids": ["folder-123"],
                    "default_allowed_principal_ids": ["group:platform"],
                    "sync_state": {
                        "cursor_token": "2026-03-19T15:00:00Z",
                        "source_cursor": {
                            "kind": "google_drive.change_token",
                            "start_page_token": "change-token-1",
                            "drive_id": "drive-001",
                            "folder_ids": ["folder-123"],
                        },
                    },
                },
                credential_auth_kind="oauth",
                credential_secret_ref="projects/test/secrets/google-drive-oauth",
            )
        },
        jobs=[
            SyncJobRecord(
                id=uuid.uuid4(),
                connector_id=connector_id,
                status="queued",
                cursor_token=None,
                stats_json={"trigger": "scheduled"},
            ),
            SyncJobRecord(
                id=uuid.uuid4(),
                connector_id=connector_id,
                status="queued",
                cursor_token=None,
                stats_json={"trigger": "scheduled"},
            ),
        ],
        source_documents={
            (connector_id, "file-123"): PersistedSourceDocument(
                id=existing_document_id,
                connector_id=connector_id,
                external_id="file-123",
                title="Shared drive plan",
                status="active",
                source_url="https://drive.google.com/file-123",
            )
        },
    )
    repository.document_chunks[existing_document_id] = []
    transport = SequenceTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes",
                (
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "changes(fileId,removed,file(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress))),nextPageToken,newStartPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("includeRemoved", "true"),
                    ("pageSize", 50),
                    ("pageToken", "change-token-1"),
                    ("restrictToMyDrive", "false"),
                    ("spaces", "drive"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(
                    {
                        "changes": [
                            {
                                "fileId": "file-123",
                                "removed": False,
                                "file": {
                                    "id": "file-123",
                                    "name": "Shared drive plan",
                                    "mimeType": "application/vnd.google-apps.document",
                                    "modifiedTime": "2026-03-19T15:30:00Z",
                                    "webViewLink": "https://drive.google.com/file-123",
                                    "driveId": "drive-001",
                                    "parents": ["folder-123"],
                                    "owners": [{"displayName": "Alex Example"}],
                                },
                            }
                        ],
                        "newStartPageToken": "change-token-2",
                    }
                ),
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes",
                (
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "changes(fileId,removed,file(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress))),nextPageToken,newStartPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("includeRemoved", "true"),
                    ("pageSize", 50),
                    ("pageToken", "change-token-2"),
                    ("restrictToMyDrive", "false"),
                    ("spaces", "drive"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(
                    {
                        "changes": [
                            {
                                "fileId": "file-123",
                                "removed": False,
                                "file": {
                                    "id": "file-123",
                                    "name": "Shared drive plan",
                                    "mimeType": "application/vnd.google-apps.document",
                                    "modifiedTime": "2026-03-19T16:30:00Z",
                                    "webViewLink": "https://drive.google.com/file-123",
                                    "driveId": "drive-001",
                                    "parents": ["folder-123"],
                                    "owners": [{"displayName": "Alex Example"}],
                                },
                            }
                        ],
                        "newStartPageToken": "change-token-3",
                    }
                ),
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): [
                json_response(drive_name()),
                json_response(drive_name()),
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(drive_folder(folder_id="folder-123", name="Roadmaps")),
                json_response(drive_folder(folder_id="folder-123", name="Roadmaps")),
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/export",
                (("mimeType", "text/plain"),),
            ): [
                HttpResponse(status_code=200, body=b"Should be hidden.", content_type="text/plain"),
                HttpResponse(status_code=200, body=b"Visible after ACL recovery.", content_type="text/plain"),
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/permissions",
                (
                    ("fields", "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                HttpResponse(
                    status_code=403,
                    body=b'{"error":{"message":"insufficient permissions"}}',
                    content_type="application/json",
                ),
                json_response(drive_permissions(drive_permission(type_="group", email_address="platform@example.com"))),
            ],
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )
    processor = SyncProcessor(repository, fetcher=fetcher)

    hidden_summary = processor.process_next_job()

    assert hidden_summary is not None
    assert hidden_summary.status == "succeeded"
    assert repository.jobs[0].stats_json["ambiguous_acl_count"] == 1
    assert repository.jobs[0].stats_json["acl_hidden_count"] == 1
    assert repository.jobs[0].stats_json["fail_closed_removed_document_count"] == 1
    assert repository.jobs[0].stats_json["removed_document_count"] == 1
    assert repository.source_documents[(connector_id, "file-123")].status == "deleted"
    assert existing_document_id not in repository.document_chunks

    recovered_summary = processor.process_next_job()

    assert recovered_summary is not None
    assert recovered_summary.status == "succeeded"
    assert repository.jobs[1].stats_json["removed_document_count"] == 0
    assert repository.connectors[connector_id].config_json["sync_state"]["source_cursor"]["start_page_token"] == "change-token-3"
    assert repository.source_documents[(connector_id, "file-123")].status == "active"
    assert repository.document_chunks[repository.source_documents[(connector_id, "file-123")].id]


def test_sync_processor_indexes_inherited_drive_group_and_domain_acl_principals() -> None:
    connector_id = uuid.uuid4()
    repository = InMemorySyncRepository(
        connectors={
            connector_id: ConnectorRecord(
                id=connector_id,
                connector_type="google_drive",
                name="Shared Drive Docs",
                status="pending",
                config_json={
                    "drive_id": "drive-001",
                    "folder_ids": ["folder-123"],
                },
                credential_auth_kind="oauth",
                credential_secret_ref="projects/test/secrets/google-drive-oauth",
            )
        },
        jobs=[
            SyncJobRecord(
                id=uuid.uuid4(),
                connector_id=connector_id,
                status="queued",
                cursor_token=None,
                stats_json={"trigger": "scheduled"},
            )
        ],
    )
    transport = SequenceTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "trashed = false"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(
                    {
                        "files": [
                            {
                                "id": "file-123",
                                "name": "Connector rollout plan",
                                "mimeType": "application/vnd.google-apps.document",
                                "modifiedTime": "2026-03-19T14:30:00Z",
                                "webViewLink": "https://drive.google.com/file-123",
                                "driveId": "drive-001",
                                "parents": ["folder-123"],
                                "owners": [{"displayName": "Alex Example"}],
                            }
                        ]
                    }
                )
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes/startPageToken",
                (
                    ("driveId", "drive-001"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response({"startPageToken": "change-token-1"})],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): [json_response(drive_name())],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(drive_folder(folder_id="folder-123", name="Roadmaps"))
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/export",
                (("mimeType", "text/plain"),),
            ): [
                HttpResponse(
                    status_code=200,
                    body=b"Ship the ingestion milestone.",
                    content_type="text/plain",
                )
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/permissions",
                (
                    ("fields", "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response({"permissions": []})],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123/permissions",
                (
                    ("fields", "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(
                    {
                        "permissions": [
                            {"type": "group", "emailAddress": "platform@example.com", "role": "organizer"},
                            {"type": "domain", "domain": "example.com", "role": "reader"},
                        ]
                    }
                )
            ],
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )
    processor = SyncProcessor(repository, fetcher=fetcher)

    summary = processor.process_next_job()

    assert summary is not None
    assert summary.status == "succeeded"
    persisted_document = repository.source_documents[(connector_id, "file-123")]
    assert persisted_document.status == "active"
    persisted_chunks = repository.document_chunks[persisted_document.id]
    assert persisted_chunks
    assert persisted_chunks[0].allowed_principal_ids == (
        "group:platform@example.com",
        "group:domain:example.com",
    )
    assert repository.jobs[0].stats_json["fetched_count"] == 1
    assert repository.connectors[connector_id].config_json["sync_state"]["source_cursor"] == {
        "kind": "google_drive.change_token",
        "start_page_token": "change-token-1",
        "drive_id": "drive-001",
        "folder_ids": ["folder-123"],
    }
