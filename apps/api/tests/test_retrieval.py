from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4
from unittest.mock import Mock

from fastapi.testclient import TestClient

from app.api.routes.retrieval import retrieval_service_dependency
from app.auth.service import CurrentActor
from app.config import Settings
from app.db.session import get_db_session
from app.db.models import ConnectorActorPrincipalKind, DocumentStatus
from data_genie_plugin_base import ConnectorType
from app.db.models import Connector, ConnectorCredential
from app.main import app
from data_genie_plugin_jira.api.acl import JiraAclAuthorizer
from app.retrieval.service import (
    RetrievalService,
    RetrievedChunkCandidate,
    search_retrieval_candidates,
    search_retrieval_candidates_with_debug,
)


class FakeRetrievalService:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def search(self, **kwargs: object) -> list[dict[str, object]]:
        self.calls.append(kwargs)
        return [
            {
                "score": 13,
                "snippet": "Retry logic for the connector preserves cursor tokens during incremental sync.",
                "citation": {
                    "document_id": uuid4(),
                    "chunk_id": uuid4(),
                    "connector_type": "jira",
                    "title": "Connector retry logic",
                    "source_url": "https://jira.example.com/browse/PLAT-17",
                    "citation_text": "Connector retry logic · chunk 1",
                },
            }
        ]


class RecordingMappingsResult:
    def all(self) -> list[dict[str, object]]:
        return []


class RecordingExecuteResult:
    def scalar_one_or_none(self):
        return None

    def mappings(self) -> RecordingMappingsResult:
        return RecordingMappingsResult()


class RecordingSession:
    def __init__(self) -> None:
        self.statements: list[object] = []

    def execute(self, statement: object) -> RecordingExecuteResult:
        self.statements.append(statement)
        return RecordingExecuteResult()

    def add(self, _value: object) -> None:
        return None

    def commit(self) -> None:
        return None


def test_jira_acl_authorizer_resolves_env_backed_base_url_and_stored_token(monkeypatch) -> None:
    monkeypatch.setenv("DATA_GENIE_TEST_JIRA_BASE_URL", "https://jira.example.com")

    session = Mock()
    authorizer = JiraAclAuthorizer(session=session)
    connector = SimpleNamespace(config_json={"base_url": "env:DATA_GENIE_TEST_JIRA_BASE_URL"})
    credential = SimpleNamespace(auth_kind="oauth", env_ref=None, value="stored-access-token")

    resolved = authorizer._resolve_access_token_and_api_base_url(
        connector=cast(Connector, connector),
        credential=cast(ConnectorCredential, credential),
    )

    assert resolved == ("stored-access-token", "https://jira.example.com")


class ScalarOneOrNoneResult:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value


class ScalarsResult:
    def __init__(self, values):
        self.values = values

    def scalars(self):
        return self

    def all(self):
        return self.values


def authenticated_headers() -> dict[str, str]:
    return {
        "X-Data-Genie-User": "alex@example.com",
        "X-Data-Genie-Name": "Alex Example",
        "X-Data-Genie-Principals": "alex@example.com,group:platform",
    }


def test_search_retrieval_candidates_filters_acl_and_connector_scope() -> None:
    allowed_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="jira",
        title="Connector retry logic",
        source_url="https://jira.example.com/browse/PLAT-17",
        citation_text="Connector retry logic · chunk 1",
        content="Retry logic for the Jira connector preserves cursor tokens.",
        allowed_principal_ids=("group:platform",),
        source_updated_at=datetime(2026, 3, 19, 12, 0, tzinfo=UTC),
        chunk_index=0,
    )
    wrong_acl_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="jira",
        title="Connector retry logic",
        source_url=None,
        citation_text="Connector retry logic · chunk 2",
        content="Retry logic visible to the sales group only.",
        allowed_principal_ids=("group:sales",),
        source_updated_at=datetime(2026, 3, 19, 12, 1, tzinfo=UTC),
        chunk_index=1,
    )
    wrong_connector_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="google_drive",
        title="Connector rollout notes",
        source_url=None,
        citation_text="Connector rollout notes · chunk 1",
        content="Retry guidance for Drive rollout.",
        allowed_principal_ids=("group:platform",),
        source_updated_at=datetime(2026, 3, 19, 12, 2, tzinfo=UTC),
        chunk_index=0,
    )

    results = search_retrieval_candidates(
        [allowed_candidate, wrong_acl_candidate, wrong_connector_candidate],
        query="connector retry",
        principal_ids=["group:platform"],
        connector_types=["jira"],
        limit=5,
    )

    assert len(results) == 1
    assert results[0].document_id == allowed_candidate.document_id
    assert results[0].connector_type == "jira"


def test_search_retrieval_candidates_builds_snippet_and_scores_matches() -> None:
    candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="google_drive",
        title="Cursor token recovery runbook",
        source_url="https://drive.google.com/file-123",
        citation_text="Cursor token recovery runbook · chunk 1",
        content=(
            "This runbook explains how cursor tokens are persisted during incremental sync. "
            "When the worker resumes, it validates the token before continuing the retrieval pass. "
            "Operators should review the stored token before forcing a retry."
        ),
        allowed_principal_ids=("group:platform", "user:alex@example.com"),
        source_updated_at=datetime(2026, 3, 19, 13, 0, tzinfo=UTC),
        chunk_index=0,
    )

    results = search_retrieval_candidates(
        [candidate],
        query="cursor tokens retrieval",
        principal_ids=["user:alex@example.com"],
        limit=3,
    )

    assert len(results) == 1
    assert results[0].score > 0
    assert "cursor tokens" in results[0].snippet.lower()
    assert results[0].citation_text == "Cursor token recovery runbook · chunk 1"


def test_search_retrieval_candidates_matches_hardened_google_drive_index_output() -> None:
    active_drive_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="google_drive",
        title="Connector rollout plan",
        source_url="https://drive.google.com/file-123",
        citation_text="Connector rollout plan · chunk 1",
        content=(
            "Document: Connector rollout plan\n\n"
            "Path: Platform Shared Drive / Roadmaps\n\n"
            "Owners: Alex Example\n\n"
            "Content:\n"
            "Ship the ingestion milestone and verify retrieval behavior after the Drive sync recovers."
        ),
        allowed_principal_ids=("group:platform", "user:alex@example.com"),
        source_updated_at=datetime(2026, 3, 19, 16, 30, tzinfo=UTC),
        chunk_index=0,
        document_metadata={"path_text": "Platform Shared Drive / Roadmaps"},
    )
    wrong_acl_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="google_drive",
        title="Finance roadmap",
        source_url="https://drive.google.com/file-999",
        citation_text="Finance roadmap · chunk 1",
        content=(
            "Document: Finance roadmap\n\n"
            "Path: Platform Shared Drive / Finance\n\n"
            "Owners: Alex Example\n\n"
            "Content:\n"
            "This stale document should not be visible to the platform group."
        ),
        allowed_principal_ids=("group:finance",),
        source_updated_at=datetime(2026, 3, 19, 16, 31, tzinfo=UTC),
        chunk_index=0,
    )

    results = search_retrieval_candidates(
        [active_drive_candidate, wrong_acl_candidate],
        query="roadmaps alex ingestion",
        principal_ids=["group:platform"],
        connector_types=["google_drive"],
        limit=5,
    )

    assert len(results) == 1
    assert results[0].document_id == active_drive_candidate.document_id
    assert results[0].connector_type == "google_drive"
    assert results[0].source_url == "https://drive.google.com/file-123"
    assert results[0].snippet == "Path: Platform Shared Drive / Roadmaps"
    assert "alex example" not in results[0].snippet.lower()
    assert results[0].citation_text == "Connector rollout plan · chunk 1"
    assert results[0].path == "Platform Shared Drive / Roadmaps"


def test_search_retrieval_candidates_matches_drive_path_for_opaque_filename() -> None:
    candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="google_drive",
        title="202501",
        source_url="https://drive.google.com/file-202501",
        citation_text="202501 · chunk 1",
        content="Document: 202501\n\nPath: shared / jonas_blenk / salary_slips\n\nNet salary and withholding details.",
        allowed_principal_ids=("group:payroll", "user:jonas@example.com"),
        source_updated_at=datetime(2026, 3, 20, 9, 0, tzinfo=UTC),
        chunk_index=0,
        document_metadata={"path": ["shared", "jonas_blenk", "salary_slips"], "path_text": "shared / jonas_blenk / salary_slips"},
    )

    results = search_retrieval_candidates(
        [candidate],
        query="jonas blenk salary slips 202501",
        principal_ids=["user:jonas@example.com"],
        connector_types=["google_drive"],
        limit=5,
    )

    assert len(results) == 1
    assert results[0].document_id == candidate.document_id
    assert results[0].path == "shared / jonas_blenk / salary_slips"
    assert results[0].snippet == "Path: shared / jonas_blenk / salary_slips"


def test_search_retrieval_candidates_prefers_title_hit_over_path_only_hit() -> None:
    title_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="google_drive",
        title="Salary slips 202501",
        source_url="https://drive.google.com/file-title",
        citation_text="Salary slips 202501 · chunk 1",
        content="Payroll export for January.",
        allowed_principal_ids=("user:jonas@example.com",),
        source_updated_at=datetime(2026, 3, 20, 11, 0, tzinfo=UTC),
        chunk_index=0,
        document_metadata={},
    )
    path_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="google_drive",
        title="202501",
        source_url="https://drive.google.com/file-path",
        citation_text="202501 · chunk 1",
        content="Document: 202501\n\nPath: shared / jonas_blenk / salary_slips",
        allowed_principal_ids=("user:jonas@example.com",),
        source_updated_at=datetime(2026, 3, 20, 11, 1, tzinfo=UTC),
        chunk_index=0,
        document_metadata={"path_text": "shared / jonas_blenk / salary_slips"},
    )

    results = search_retrieval_candidates(
        [path_candidate, title_candidate],
        query="salary slips 202501",
        principal_ids=["user:jonas@example.com"],
        connector_types=["google_drive"],
        limit=5,
    )

    assert len(results) == 2
    assert results[0].document_id == title_candidate.document_id


def test_search_retrieval_candidates_prefers_path_hit_over_unrelated_body_hit() -> None:
    path_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="google_drive",
        title="202501",
        source_url="https://drive.google.com/file-path",
        citation_text="202501 · chunk 1",
        content="Document: 202501\n\nPath: shared / jonas_blenk / salary_slips",
        allowed_principal_ids=("user:jonas@example.com",),
        source_updated_at=datetime(2026, 3, 20, 11, 0, tzinfo=UTC),
        chunk_index=0,
        document_metadata={"path_text": "shared / jonas_blenk / salary_slips"},
    )
    body_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="google_drive",
        title="Payroll export",
        source_url="https://drive.google.com/file-body",
        citation_text="Payroll export · chunk 1",
        content="A general summary mentions salary once without the folder context.",
        allowed_principal_ids=("user:jonas@example.com",),
        source_updated_at=datetime(2026, 3, 20, 11, 1, tzinfo=UTC),
        chunk_index=0,
        document_metadata={},
    )

    results = search_retrieval_candidates(
        [body_candidate, path_candidate],
        query="jonas blenk salary slips",
        principal_ids=["user:jonas@example.com"],
        connector_types=["google_drive"],
        limit=5,
    )

    assert len(results) == 2
    assert results[0].document_id == path_candidate.document_id


def test_search_retrieval_candidates_filters_noisy_tabular_lines_from_snippet() -> None:
    candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="google_drive",
        title="JobelHome Report 2026",
        source_url="https://drive.google.com/file-777",
        citation_text="JobelHome Report 2026 · chunk 1",
        content=(
            "Document: JobelHome Report 2026\n\n"
            "Path: Reports / 2026\n\n"
            "Content:\n"
            "Jobelhome revenue was 10k EUR in 2026.\n"
            "Last Name | Invoice | Payment | Other | Hint | Group | Payout | Price / Night | Month\n"
            "INV/2026/01 | ..."
        ),
        allowed_principal_ids=("group:platform",),
        source_updated_at=datetime(2026, 3, 19, 16, 30, tzinfo=UTC),
        chunk_index=0,
    )

    results = search_retrieval_candidates(
        [candidate],
        query="jobelhome revenue 2026",
        principal_ids=["group:platform"],
        connector_types=["google_drive"],
        limit=5,
    )

    assert len(results) == 1
    assert "10k eur in 2026" in results[0].snippet.lower()
    assert "invoice | payment" not in results[0].snippet.lower()


def test_search_retrieval_candidates_matches_hardened_google_drive_inherited_acl_output() -> None:
    inherited_acl_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="google_drive",
        title="Shared drive organizer guide",
        source_url="https://drive.google.com/file-456",
        citation_text="Shared drive organizer guide · chunk 1",
        content=(
            "Document: Shared drive organizer guide\n\n"
            "Path: Platform Shared Drive / Roadmaps\n\n"
            "Owners: Alex Example\n\n"
            "Content:\n"
            "Organizer access on the parent folder and domain-wide reader permissions are inherited during indexing."
        ),
        allowed_principal_ids=("group:platform@example.com", "group:domain:example.com"),
        source_updated_at=datetime(2026, 3, 19, 17, 0, tzinfo=UTC),
        chunk_index=0,
        document_metadata={"path_text": "Platform Shared Drive / Roadmaps"},
    )

    results = search_retrieval_candidates(
        [inherited_acl_candidate],
        query="organizer domain reader inherited indexing",
        principal_ids=["group:domain:example.com"],
        connector_types=["google_drive"],
        limit=5,
    )

    assert len(results) == 1
    assert results[0].document_id == inherited_acl_candidate.document_id
    assert results[0].source_url == "https://drive.google.com/file-456"
    assert "organizer access" in results[0].snippet.lower()


def test_search_retrieval_candidates_keeps_vector_matches_with_weak_lexical_overlap() -> None:
    candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="google_drive",
        title="Roadmap planning guide",
        source_url="https://drive.google.com/file-789",
        citation_text="Roadmap planning guide · chunk 1",
        content="This document explains milestone sequencing and delivery planning for the roadmap review.",
        allowed_principal_ids=("group:platform",),
        source_updated_at=datetime(2026, 3, 19, 18, 0, tzinfo=UTC),
        chunk_index=0,
        vector_distance=0.15,
    )

    results = search_retrieval_candidates(
        [candidate],
        query="program timeline",
        principal_ids=["group:platform"],
        connector_types=["google_drive"],
        limit=5,
    )

    assert len(results) == 1
    assert results[0].document_id == candidate.document_id


def test_search_retrieval_candidates_prefers_broader_term_coverage() -> None:
    title_only_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="jira",
        title="Cursor guide",
        source_url="https://jira.example.com/browse/PLAT-201",
        citation_text="Cursor guide · chunk 1",
        content="This note is mostly about rollout planning and does not cover the retry path.",
        allowed_principal_ids=("group:platform",),
        source_updated_at=datetime(2026, 3, 19, 18, 0, tzinfo=UTC),
        chunk_index=0,
    )
    broader_match_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="jira",
        title="Incremental sync troubleshooting",
        source_url="https://jira.example.com/browse/PLAT-202",
        citation_text="Incremental sync troubleshooting · chunk 1",
        content=(
            "When cursor recovery fails, operators should review the retry path and re-run the sync "
            "after validating the preserved cursor state."
        ),
        allowed_principal_ids=("group:platform",),
        source_updated_at=datetime(2026, 3, 19, 17, 0, tzinfo=UTC),
        chunk_index=0,
    )

    results = search_retrieval_candidates(
        [title_only_candidate, broader_match_candidate],
        query="cursor recovery retry",
        principal_ids=["group:platform"],
        connector_types=["jira"],
        limit=5,
    )

    assert len(results) == 2
    assert results[0].document_id == broader_match_candidate.document_id
    assert results[0].score > results[1].score


def test_search_retrieval_candidates_reports_percentage_score_below_100() -> None:
    candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="jira",
        title="cursor recovery retry",
        source_url="https://jira.example.com/browse/PLAT-203",
        citation_text="cursor recovery retry",
        content="cursor recovery retry cursor recovery retry cursor recovery retry",
        allowed_principal_ids=("group:platform",),
        source_updated_at=datetime(2026, 3, 19, 19, 0, tzinfo=UTC),
        chunk_index=0,
        vector_distance=0.0,
    )

    results = search_retrieval_candidates(
        [candidate],
        query="cursor recovery retry",
        principal_ids=["group:platform"],
        connector_types=["jira"],
        limit=5,
    )

    assert len(results) == 1
    assert 0 < results[0].score < 100


def test_search_retrieval_candidates_prefers_hybrid_rrf_match_over_single_signal_match() -> None:
    hybrid_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="jira",
        title="Retry planning",
        source_url="https://jira.example.com/browse/PLAT-301",
        citation_text="Retry planning · chunk 1",
        content="Cursor recovery and retry steps for operators.",
        allowed_principal_ids=("group:platform",),
        source_updated_at=datetime(2026, 3, 19, 18, 30, tzinfo=UTC),
        chunk_index=0,
        vector_distance=0.18,
        vector_rank=2,
        lexical_rank=2,
    )
    single_signal_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="jira",
        title="Retry planning",
        source_url="https://jira.example.com/browse/PLAT-302",
        citation_text="Retry planning · chunk 1",
        content="Cursor recovery and retry steps for operators.",
        allowed_principal_ids=("group:platform",),
        source_updated_at=datetime(2026, 3, 19, 18, 29, tzinfo=UTC),
        chunk_index=0,
        vector_distance=0.05,
        vector_rank=1,
        lexical_rank=None,
    )

    results = search_retrieval_candidates(
        [single_signal_candidate, hybrid_candidate],
        query="cursor recovery retry",
        principal_ids=["group:platform"],
        connector_types=["jira"],
        limit=5,
    )

    assert len(results) == 2
    assert results[0].document_id == hybrid_candidate.document_id


def test_search_retrieval_candidates_reranks_top_pool_for_better_ordered_term_match() -> None:
    scattered_match_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="jira",
        title="Retry notes",
        source_url="https://jira.example.com/browse/PLAT-401",
        citation_text="Retry notes · chunk 1",
        content="Retry guidance is documented here. Additional cursor details appear later. Recovery steps are separate.",
        allowed_principal_ids=("group:platform",),
        source_updated_at=datetime(2026, 3, 19, 18, 31, tzinfo=UTC),
        chunk_index=0,
    )
    ordered_match_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="jira",
        title="Retry notes",
        source_url="https://jira.example.com/browse/PLAT-402",
        citation_text="Retry notes · chunk 1",
        content="The cursor recovery workflow recommends a retry after validating the preserved state.",
        allowed_principal_ids=("group:platform",),
        source_updated_at=datetime(2026, 3, 19, 18, 30, tzinfo=UTC),
        chunk_index=0,
    )

    results, debug = search_retrieval_candidates_with_debug(
        [scattered_match_candidate, ordered_match_candidate],
        query="cursor recovery retry",
        principal_ids=["group:platform"],
        connector_types=["jira"],
        limit=2,
    )

    assert len(results) == 2
    assert results[0].document_id == ordered_match_candidate.document_id
    assert debug["reranked_candidate_count"] == 2
    assert debug["rerank_promoted_count"] == 1


def test_search_retrieval_candidates_matches_accented_query_terms() -> None:
    candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="google_drive",
        title="Resume review notes",
        source_url="https://drive.google.com/file-resume",
        citation_text="Resume review notes · chunk 1",
        content="This resume review covers hiring feedback and next steps.",
        allowed_principal_ids=("group:platform",),
        source_updated_at=datetime(2026, 3, 20, 12, 0, tzinfo=UTC),
        chunk_index=0,
    )

    results = search_retrieval_candidates(
        [candidate],
        query="résumé review",
        principal_ids=["group:platform"],
        connector_types=["google_drive"],
        limit=3,
    )

    assert len(results) == 1
    assert results[0].title == "Resume review notes"


def test_retrieval_service_load_candidates_filters_to_active_documents() -> None:
    session = RecordingSession()
    service = RetrievalService(session=session, embedding_provider=Mock())  # type: ignore[arg-type]

    results = service._load_candidates(
        query="connector retry",
        principal_ids=["group:platform"],
        connector_types=["jira"],
        limit=5,
    )

    assert results == []
    compiled = str(
        cast(Any, session.statements[0]).compile(compile_kwargs={"literal_binds": True})
    )
    assert f"source_documents.status = '{DocumentStatus.ACTIVE.value}'" in compiled


def test_retrieval_service_load_candidates_merges_vector_and_lexical_results(monkeypatch) -> None:
    service = RetrievalService(session=Mock())
    shared_chunk_id = uuid4()
    shared_document_id = uuid4()

    vector_candidate = RetrievedChunkCandidate(
        chunk_id=shared_chunk_id,
        document_id=shared_document_id,
        connector_type="google_drive",
        title="Quarterly roadmap",
        source_url="https://drive.google.com/file-vector",
        citation_text="Quarterly roadmap · chunk 1",
        content="Roadmap notes about platform sequencing.",
        allowed_principal_ids=("group:platform",),
        source_updated_at=datetime(2026, 3, 20, 9, 0, tzinfo=UTC),
        chunk_index=0,
        vector_distance=0.12,
    )
    lexical_only_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_type="google_drive",
        title="Retry checklist",
        source_url="https://drive.google.com/file-lexical",
        citation_text="Retry checklist · chunk 1",
        content="Retry steps for a failed sync.",
        allowed_principal_ids=("group:platform",),
        source_updated_at=datetime(2026, 3, 20, 10, 0, tzinfo=UTC),
        chunk_index=0,
    )
    lexical_duplicate_candidate = RetrievedChunkCandidate(
        chunk_id=shared_chunk_id,
        document_id=shared_document_id,
        connector_type="google_drive",
        title="Quarterly roadmap",
        source_url="https://drive.google.com/file-vector",
        citation_text="Quarterly roadmap · chunk 1",
        content="Roadmap notes about platform sequencing.",
        allowed_principal_ids=("group:platform",),
        source_updated_at=datetime(2026, 3, 20, 9, 0, tzinfo=UTC),
        chunk_index=0,
    )

    monkeypatch.setattr(
        RetrievalService,
        "_load_vector_candidates",
        lambda self, **kwargs: [vector_candidate],
    )
    monkeypatch.setattr(
        RetrievalService,
        "_load_lexical_candidates",
        lambda self, **kwargs: [lexical_only_candidate, lexical_duplicate_candidate],
    )

    results = service._load_candidates(
        query="roadmap retry",
        query_embedding=[0.1, 0.2],
        principal_ids=["group:platform"],
        connector_types=["google_drive"],
        limit=5,
    )

    assert [candidate.chunk_id for candidate in results] == [
        vector_candidate.chunk_id,
        lexical_only_candidate.chunk_id,
    ]
    assert results[0].vector_distance == 0.12


def test_retrieval_service_authorizes_jira_candidates_from_connector_identity() -> None:
    session = Mock()
    service = RetrievalService(session=session)
    connector_id = uuid4()
    actor_user_id = uuid4()
    jira_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_id=connector_id,
        connector_type="jira",
        title="Retry orchestration hardening",
        source_url="https://jira.example.com/browse/PLAT-17",
        citation_text="Retry orchestration hardening · chunk 1",
        content="Retry orchestration hardening for Jira sync.",
        allowed_principal_ids=(),
        document_metadata={
            "jira_acl": {
                "is_complete": True,
                "browse_holders": [{"type": "group", "value": "jira-group-1", "parameter": "jira-engineering"}],
                "issue_security_level_id": None,
                "issue_security_holders": [],
                "reporter_account_id": None,
                "assignee_account_id": None,
            }
        },
        chunk_metadata={},
        source_updated_at=datetime(2026, 3, 20, 11, 0, tzinfo=UTC),
        chunk_index=0,
    )
    actor = CurrentActor(
        email="alex@example.com",
        display_name="Alex Example",
        identity_provider="development",
        is_admin=False,
        is_auditor=False,
        principal_ids=["user:alex@example.com"],
        user_id=actor_user_id,
    )
    identity = SimpleNamespace(id=uuid4(), external_user_id="jira-account-123")
    principals = [
        SimpleNamespace(
            principal_kind=ConnectorActorPrincipalKind.JIRA_GROUP,
            external_principal_id="jira-group-1",
        )
    ]
    session.execute.side_effect = [ScalarOneOrNoneResult(identity), ScalarsResult(principals)]

    results, debug = service._authorize_candidates([jira_candidate], principal_ids=actor.principal_ids, actor=actor)

    assert len(results) == 1
    assert results[0].document_id == jira_candidate.document_id
    assert results[0].allowed_principal_ids == ("user:alex@example.com",)
    assert debug["reason_counts"] == {"allowed_native_acl": 1}


def test_retrieval_service_lazily_syncs_jira_identity_from_email(monkeypatch) -> None:
    session = Mock()
    service = RetrievalService(session=session)
    connector_id = uuid4()
    actor_user_id = uuid4()
    jira_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_id=connector_id,
        connector_type="jira",
        title="Restricted issue",
        source_url="https://jira.example.com/browse/PLAT-99",
        citation_text="Restricted issue · chunk 1",
        content="Restricted Jira issue content.",
        allowed_principal_ids=("group:legacy-platform",),
        document_metadata={
            "jira_acl": {
                "is_complete": True,
                "browse_holders": [{"type": "user", "account_id": "jira-account-123"}],
                "issue_security_level_id": None,
                "issue_security_holders": [],
                "reporter_account_id": None,
                "assignee_account_id": None,
            }
        },
        chunk_metadata={},
        source_updated_at=datetime(2026, 3, 20, 11, 30, tzinfo=UTC),
        chunk_index=0,
    )
    actor = CurrentActor(
        email="alex@example.com",
        display_name="Alex Example",
        identity_provider="development",
        is_admin=False,
        is_auditor=False,
        principal_ids=["user:alex@example.com"],
        user_id=actor_user_id,
    )
    identity = SimpleNamespace(id=uuid4(), external_user_id="jira-account-123")
    session.execute.side_effect = [
        ScalarOneOrNoneResult(None),
        ScalarsResult(
            [
                SimpleNamespace(
                    principal_kind=ConnectorActorPrincipalKind.JIRA_GROUP,
                    external_principal_id="jira-group-1",
                )
            ]
        ),
    ]
    monkeypatch.setattr(
        JiraAclAuthorizer,
        "_sync_identity_from_email",
        lambda self, **kwargs: identity,
    )

    results, debug = service._authorize_candidates([jira_candidate], principal_ids=actor.principal_ids, actor=actor)

    assert len(results) == 1
    assert results[0].document_id == jira_candidate.document_id
    assert debug["reason_counts"] == {"allowed_native_acl": 1}


def test_retrieval_service_fails_closed_when_jira_identity_lookup_cannot_resolve_user(monkeypatch) -> None:
    session = Mock()
    service = RetrievalService(session=session)
    connector_id = uuid4()
    actor_user_id = uuid4()
    jira_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_id=connector_id,
        connector_type="jira",
        title="Restricted issue",
        source_url="https://jira.example.com/browse/PLAT-99",
        citation_text="Restricted issue · chunk 1",
        content="Restricted Jira issue content.",
        allowed_principal_ids=("group:legacy-platform",),
        document_metadata={
            "jira_acl": {
                "is_complete": True,
                "browse_holders": [{"type": "user", "account_id": "jira-account-123"}],
                "issue_security_level_id": None,
                "issue_security_holders": [],
                "reporter_account_id": None,
                "assignee_account_id": None,
            }
        },
        chunk_metadata={},
        source_updated_at=datetime(2026, 3, 20, 11, 30, tzinfo=UTC),
        chunk_index=0,
    )
    actor = CurrentActor(
        email="alex@example.com",
        display_name="Alex Example",
        identity_provider="development",
        is_admin=False,
        is_auditor=False,
        principal_ids=["user:alex@example.com"],
        user_id=actor_user_id,
    )
    session.execute.side_effect = [ScalarOneOrNoneResult(None)]
    monkeypatch.setattr(
        JiraAclAuthorizer,
        "_sync_identity_from_email",
        lambda self, **kwargs: None,
    )

    results, debug = service._authorize_candidates([jira_candidate], principal_ids=actor.principal_ids, actor=actor)

    assert results == []
    assert debug["reason_counts"] == {"missing_identity_mapping": 1}


def test_retrieval_service_falls_back_to_indexed_principals_when_jira_identity_lookup_is_missing(monkeypatch) -> None:
    session = Mock()
    service = RetrievalService(session=session)
    connector_id = uuid4()
    actor_user_id = uuid4()
    jira_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_id=connector_id,
        connector_type="jira",
        title="Restricted issue",
        source_url="https://jira.example.com/browse/PLAT-99",
        citation_text="Restricted issue · chunk 1",
        content="Restricted Jira issue content.",
        allowed_principal_ids=("user:alex@example.com", "group:platform"),
        document_metadata={
            "jira_acl": {
                "is_complete": True,
                "browse_holders": [{"type": "user", "account_id": "jira-account-123"}],
                "issue_security_level_id": None,
                "issue_security_holders": [],
                "reporter_account_id": None,
                "assignee_account_id": None,
            }
        },
        chunk_metadata={},
        source_updated_at=datetime(2026, 3, 20, 11, 30, tzinfo=UTC),
        chunk_index=0,
    )
    actor = CurrentActor(
        email="alex@example.com",
        display_name="Alex Example",
        identity_provider="development",
        is_admin=False,
        is_auditor=False,
        principal_ids=["user:alex@example.com"],
        user_id=actor_user_id,
    )
    session.execute.side_effect = [ScalarOneOrNoneResult(None)]
    monkeypatch.setattr(
        JiraAclAuthorizer,
        "_sync_identity_from_email",
        lambda self, **kwargs: None,
    )

    results, debug = service._authorize_candidates([jira_candidate], principal_ids=actor.principal_ids, actor=actor)

    assert len(results) == 1
    assert results[0].document_id == jira_candidate.document_id
    assert results[0].allowed_principal_ids == jira_candidate.allowed_principal_ids
    assert debug["reason_counts"] == {"allowed_legacy_principal_acl": 1}


def test_retrieval_service_requires_issue_security_match_for_jira_candidate() -> None:
    session = Mock()
    service = RetrievalService(session=session)
    connector_id = uuid4()
    actor_user_id = uuid4()
    jira_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_id=connector_id,
        connector_type="jira",
        title="Security gated issue",
        source_url="https://jira.example.com/browse/PLAT-55",
        citation_text="Security gated issue · chunk 1",
        content="Security gated Jira issue content.",
        allowed_principal_ids=(),
        document_metadata={
            "jira_acl": {
                "is_complete": True,
                "browse_holders": [{"type": "group", "value": "jira-group-1"}],
                "issue_security_level_id": "10001",
                "issue_security_holders": [{"type": "group", "value": "jira-group-2"}],
                "reporter_account_id": None,
                "assignee_account_id": None,
            }
        },
        chunk_metadata={},
        source_updated_at=datetime(2026, 3, 20, 12, 0, tzinfo=UTC),
        chunk_index=0,
    )
    actor = CurrentActor(
        email="alex@example.com",
        display_name="Alex Example",
        identity_provider="development",
        is_admin=False,
        is_auditor=False,
        principal_ids=["user:alex@example.com"],
        user_id=actor_user_id,
    )
    identity = SimpleNamespace(id=uuid4(), external_user_id="jira-account-123")

    session.execute.side_effect = [
        ScalarOneOrNoneResult(identity),
        ScalarsResult(
            [
                SimpleNamespace(
                    principal_kind=ConnectorActorPrincipalKind.JIRA_GROUP,
                    external_principal_id="jira-group-1",
                )
            ]
        ),
    ]
    denied_results, denied_debug = service._authorize_candidates([jira_candidate], principal_ids=actor.principal_ids, actor=actor)
    assert denied_results == []
    assert denied_debug["reason_counts"] == {"jira_acl_denied": 1}

    session = Mock()
    service = RetrievalService(session=session)
    session.execute.side_effect = [
        ScalarOneOrNoneResult(identity),
        ScalarsResult(
            [
                SimpleNamespace(
                    principal_kind=ConnectorActorPrincipalKind.JIRA_GROUP,
                    external_principal_id="jira-group-1",
                ),
                SimpleNamespace(
                    principal_kind=ConnectorActorPrincipalKind.JIRA_GROUP,
                    external_principal_id="jira-group-2",
                ),
            ]
        ),
    ]

    allowed_results, allowed_debug = service._authorize_candidates([jira_candidate], principal_ids=actor.principal_ids, actor=actor)

    assert len(allowed_results) == 1
    assert allowed_results[0].document_id == jira_candidate.document_id
    assert allowed_debug["reason_counts"] == {"allowed_native_acl": 1}


def test_retrieval_service_authorizes_project_role_holder_from_serialized_account_ids() -> None:
    session = Mock()
    service = RetrievalService(session=session)
    connector_id = uuid4()
    actor_user_id = uuid4()
    jira_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_id=connector_id,
        connector_type="jira",
        title="Project role gated issue",
        source_url="https://jira.example.com/browse/PLAT-56",
        citation_text="Project role gated issue · chunk 1",
        content="Project role gated Jira issue content.",
        allowed_principal_ids=(),
        document_metadata={
            "jira_acl": {
                "is_complete": True,
                "browse_holders": [
                    {
                        "type": "projectRole",
                        "value": "10360",
                        "user_account_ids": ["jira-account-123"],
                    }
                ],
                "issue_security_level_id": None,
                "issue_security_holders": [],
                "reporter_account_id": None,
                "assignee_account_id": None,
            }
        },
        chunk_metadata={},
        source_updated_at=datetime(2026, 3, 20, 12, 0, tzinfo=UTC),
        chunk_index=0,
    )
    actor = CurrentActor(
        email="alex@example.com",
        display_name="Alex Example",
        identity_provider="development",
        is_admin=False,
        is_auditor=False,
        principal_ids=["user:alex@example.com"],
        user_id=actor_user_id,
    )
    identity = SimpleNamespace(id=uuid4(), external_user_id="jira-account-123")
    session.execute.side_effect = [ScalarOneOrNoneResult(identity), ScalarsResult([])]

    results, debug = service._authorize_candidates([jira_candidate], principal_ids=actor.principal_ids, actor=actor)

    assert len(results) == 1
    assert results[0].document_id == jira_candidate.document_id
    assert debug["reason_counts"] == {"allowed_native_acl": 1}


def test_retrieval_service_authorizes_project_role_holder_from_group_ids_even_when_user_account_ids_are_present() -> None:
    session = Mock()
    service = RetrievalService(session=session)
    connector_id = uuid4()
    actor_user_id = uuid4()
    jira_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_id=connector_id,
        connector_type="jira",
        title="Project role and group gated issue",
        source_url="https://jira.example.com/browse/PLAT-57",
        citation_text="Project role and group gated issue · chunk 1",
        content="Project role and group gated Jira issue content.",
        allowed_principal_ids=(),
        document_metadata={
            "jira_acl": {
                "is_complete": True,
                "browse_holders": [
                    {
                        "type": "projectRole",
                        "value": "10214",
                        "user_account_ids": ["jira-account-other"],
                        "group_ids": ["jira-group-1"],
                    }
                ],
                "issue_security_level_id": None,
                "issue_security_holders": [],
                "reporter_account_id": None,
                "assignee_account_id": None,
            }
        },
        chunk_metadata={},
        source_updated_at=datetime(2026, 3, 20, 12, 0, tzinfo=UTC),
        chunk_index=0,
    )
    actor = CurrentActor(
        email="alex@example.com",
        display_name="Alex Example",
        identity_provider="development",
        is_admin=False,
        is_auditor=False,
        principal_ids=["user:alex@example.com"],
        user_id=actor_user_id,
    )
    identity = SimpleNamespace(id=uuid4(), external_user_id="jira-account-123")
    session.execute.side_effect = [
        ScalarOneOrNoneResult(identity),
        ScalarsResult(
            [
                SimpleNamespace(
                    principal_kind=ConnectorActorPrincipalKind.JIRA_GROUP,
                    external_principal_id="jira-group-1",
                )
            ]
        ),
    ]

    results, debug = service._authorize_candidates([jira_candidate], principal_ids=actor.principal_ids, actor=actor)

    assert len(results) == 1
    assert results[0].document_id == jira_candidate.document_id
    assert debug["reason_counts"] == {"allowed_native_acl": 1}


def test_retrieval_service_authorizes_jira_candidate_for_assignee_and_reporter_holders() -> None:
    connector_id = uuid4()
    actor_user_id = uuid4()
    actor = CurrentActor(
        email="alex@example.com",
        display_name="Alex Example",
        identity_provider="development",
        is_admin=False,
        is_auditor=False,
        principal_ids=["user:alex@example.com"],
        user_id=actor_user_id,
    )
    identity = SimpleNamespace(id=uuid4(), external_user_id="jira-account-123")
    assignee_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_id=connector_id,
        connector_type="jira",
        title="Assigned issue",
        source_url="https://jira.example.com/browse/PLAT-77",
        citation_text="Assigned issue · chunk 1",
        content="Assigned Jira issue content.",
        allowed_principal_ids=(),
        document_metadata={
            "jira_acl": {
                "is_complete": True,
                "browse_holders": [{"type": "assignee"}],
                "issue_security_level_id": None,
                "issue_security_holders": [],
                "reporter_account_id": "jira-account-other",
                "assignee_account_id": "jira-account-123",
            }
        },
        chunk_metadata={},
        source_updated_at=datetime(2026, 3, 20, 12, 30, tzinfo=UTC),
        chunk_index=0,
    )
    reporter_candidate = RetrievedChunkCandidate(
        chunk_id=uuid4(),
        document_id=uuid4(),
        connector_id=connector_id,
        connector_type="jira",
        title="Reported issue",
        source_url="https://jira.example.com/browse/PLAT-78",
        citation_text="Reported issue · chunk 1",
        content="Reported Jira issue content.",
        allowed_principal_ids=(),
        document_metadata={
            "jira_acl": {
                "is_complete": True,
                "browse_holders": [{"type": "reporter"}],
                "issue_security_level_id": None,
                "issue_security_holders": [],
                "reporter_account_id": "jira-account-123",
                "assignee_account_id": "jira-account-other",
            }
        },
        chunk_metadata={},
        source_updated_at=datetime(2026, 3, 20, 12, 31, tzinfo=UTC),
        chunk_index=0,
    )

    session = Mock()
    service = RetrievalService(session=session)
    session.execute.side_effect = [ScalarOneOrNoneResult(identity), ScalarsResult([])]
    assignee_results, _assignee_debug = service._authorize_candidates([assignee_candidate], principal_ids=actor.principal_ids, actor=actor)

    session = Mock()
    service = RetrievalService(session=session)
    session.execute.side_effect = [ScalarOneOrNoneResult(identity), ScalarsResult([])]
    reporter_results, _reporter_debug = service._authorize_candidates([reporter_candidate], principal_ids=actor.principal_ids, actor=actor)

    assert len(assignee_results) == 1
    assert assignee_results[0].document_id == assignee_candidate.document_id
    assert len(reporter_results) == 1
    assert reporter_results[0].document_id == reporter_candidate.document_id


def test_retrieval_route_requires_authentication(monkeypatch) -> None:
    app.dependency_overrides[get_db_session] = lambda: Mock()
    monkeypatch.setattr(
        "app.auth.service.get_settings",
        lambda: Settings(auth_mode="development", dev_user_email=None),
    )
    client = TestClient(app)
    try:
        response = client.post("/api/retrieval/query", json={"query": "connector retry"})
    finally:
        app.dependency_overrides.pop(get_db_session, None)

    assert response.status_code == 401


def test_retrieval_route_uses_service_dependency_and_returns_citations() -> None:
    fake_service = FakeRetrievalService()
    app.dependency_overrides[retrieval_service_dependency] = lambda: fake_service
    client = TestClient(app)

    try:
        response = client.post(
            "/api/retrieval/query",
            headers=authenticated_headers(),
            json={
                "query": "connector retry",
                "limit": 3,
                "connector_types": ["jira"],
            },
        )
    finally:
        app.dependency_overrides.pop(retrieval_service_dependency, None)

    assert response.status_code == 200
    payload = response.json()
    assert payload["query"] == "connector retry"
    assert payload["results"][0]["citation"]["connector_type"] == "jira"
    assert fake_service.calls[0]["principal_ids"] == [
        "user:alex@example.com",
        "group:platform",
        "group:domain:example.com",
    ]
    assert fake_service.calls[0]["limit"] == 3


def test_retrieval_route_forwards_lexical_search_preference() -> None:
    fake_service = FakeRetrievalService()
    app.dependency_overrides[retrieval_service_dependency] = lambda: fake_service
    client = TestClient(app)

    try:
        response = client.post(
            "/api/retrieval/query",
            headers=authenticated_headers(),
            json={
                "query": "connector retry",
                "limit": 3,
                "connector_types": ["jira"],
                "lexical_enabled": False,
            },
        )
    finally:
        app.dependency_overrides.pop(retrieval_service_dependency, None)

    assert response.status_code == 200
    assert fake_service.calls[0]["lexical_enabled"] is False


def test_retrieval_route_ignores_search_languages() -> None:
    fake_service = FakeRetrievalService()
    app.dependency_overrides[retrieval_service_dependency] = lambda: fake_service
    client = TestClient(app)

    try:
        response = client.post(
            "/api/retrieval/query",
            headers=authenticated_headers(),
            json={
                "query": "Lohnzettel 202501",
                "limit": 3,
                "connector_types": ["google_drive"],
                "search_languages": ["de", "en"],
            },
        )
    finally:
        app.dependency_overrides.pop(retrieval_service_dependency, None)

    assert response.status_code == 200
    assert "search_languages" not in fake_service.calls[0]


def test_retrieval_route_uses_configured_dev_user_principal_without_headers(monkeypatch) -> None:
    fake_service = FakeRetrievalService()
    monkeypatch.setattr(
        "app.auth.service.get_settings",
        lambda: Settings(auth_mode="development", dev_user_email="drive-user@example.com"),
    )
    monkeypatch.setattr("app.auth.service.ensure_actor_persisted", lambda _session, actor: actor)
    app.dependency_overrides[retrieval_service_dependency] = lambda: fake_service
    app.dependency_overrides[get_db_session] = lambda: Mock()
    client = TestClient(app)

    try:
        response = client.post(
            "/api/retrieval/query",
            json={"query": "drive access", "limit": 3, "connector_types": ["google_drive"]},
        )
    finally:
        app.dependency_overrides.pop(retrieval_service_dependency, None)
        app.dependency_overrides.pop(get_db_session, None)

    assert response.status_code == 200
    assert fake_service.calls[0]["principal_ids"] == [
        "user:drive-user@example.com",
        "group:domain:example.com",
    ]


def test_retrieval_route_persists_authenticated_actor(monkeypatch) -> None:
    persisted_calls: list[object] = []
    session = Mock()
    app.dependency_overrides[get_db_session] = lambda: session
    monkeypatch.setattr(
        "app.auth.service.ensure_actor_persisted",
        lambda db_session, actor: persisted_calls.append(actor) or actor,
    )
    fake_service = FakeRetrievalService()
    app.dependency_overrides[retrieval_service_dependency] = lambda: fake_service
    client = TestClient(app)

    try:
        response = client.post(
            "/api/retrieval/query",
            headers=authenticated_headers(),
            json={"query": "connector retry", "limit": 3, "connector_types": ["jira"]},
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        app.dependency_overrides.pop(retrieval_service_dependency, None)

    assert response.status_code == 200
    assert len(persisted_calls) == 1
    session.commit.assert_called_once()


def test_retrieval_service_persists_actor_before_auditing(monkeypatch) -> None:
    session = Mock()
    service = RetrievalService(session=session)
    actor = CurrentActor(
        email="alex@example.com",
        display_name="Alex Example",
        identity_provider="development",
        is_admin=False,
        is_auditor=False,
        principal_ids=["user:alex@example.com"],
    )
    persisted_actor = CurrentActor(
        email="alex@example.com",
        display_name="Alex Example",
        identity_provider="development",
        is_admin=False,
        is_auditor=False,
        principal_ids=["user:alex@example.com", "group:platform"],
    )

    monkeypatch.setattr(
        "app.retrieval.service.ensure_actor_persisted",
        lambda db_session, current_actor: persisted_actor,
    )
    monkeypatch.setattr(
        RetrievalService,
        "retrieve_hits_with_debug",
        lambda self, **kwargs: (
            [
                type(
                    "Hit",
                    (),
                    {
                        "score": 5,
                        "snippet": "retry snippet",
                        "document_id": uuid4(),
                        "chunk_id": uuid4(),
                        "connector_type": "jira",
                        "title": "Retry policy",
                        "source_url": "https://jira.example.com/browse/PLAT-1",
                        "citation_text": "Retry policy · chunk 1",
                        "path": None,
                    },
                )()
            ],
            {"jira_acl": {"mode_counts": {"enforced": 1}}},
        ),
    )

    result = service.search(
        query="retry",
        principal_ids=actor.principal_ids,
        limit=3,
        connector_types=["jira"],
        actor=actor,
        request_id="req-1",
    )

    first_result = cast(dict[str, object], result[0])
    citation = cast(dict[str, object], first_result["citation"])
    assert citation["connector_type"] == "jira"
    session.add.assert_called_once()
    session.commit.assert_called_once()
