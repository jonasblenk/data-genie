from __future__ import annotations

from datetime import UTC, datetime
import json
from types import SimpleNamespace
from typing import cast
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.approvals.secrets import SecretResolver
from app.auth.service import CurrentActor
from data_genie_plugin_jira.api.tools.read import AuthorizedJiraIssue, JiraIssueReadTool
from data_genie_plugin_jira.api.tools.search import JiraSearchTool
from data_genie_plugin_jira.api.tools.write import JiraWriteActionTool
from app.db.models import DocumentStatus


def make_actor(*, email: str = "alex@example.com", principal_ids: list[str] | None = None) -> CurrentActor:
    return CurrentActor(
        email=email,
        display_name="Alex Example",
        identity_provider="test",
        is_admin=False,
        is_auditor=False,
        principal_ids=principal_ids or [f"user:{email}"],
        user_id=uuid4(),
    )


class StaticSecretResolver(SecretResolver):
    def __init__(self, values: dict[str, str]) -> None:
        self.values = values

    def resolve(self, env_ref: str) -> str:
        return self.values[env_ref]


class RecordingTransport:
    def __init__(self, response_body: bytes | None = None, *, status_code: int = 200) -> None:
        self.response_body = response_body or json.dumps(
            {
                "key": "PLAT-17",
                "self": "https://jira.example.com/rest/api/3/issue/PLAT-17",
                "fields": {
                    "summary": "Retry orchestration hardening",
                    "status": {"name": "In Progress"},
                    "assignee": {"displayName": "Alex Example"},
                    "labels": ["platform", "reliability"],
                    "description": {
                        "type": "doc",
                        "content": [
                            {"type": "paragraph", "content": [{"type": "text", "text": "Harden retry orchestration."}]}
                        ],
                    },
                    "comment": {
                        "comments": [
                            {
                                "author": {"displayName": "Sam Reviewer"},
                                "updated": "2026-03-20T10:00:00.000Z",
                                "body": {
                                    "type": "doc",
                                    "content": [
                                        {
                                            "type": "paragraph",
                                            "content": [{"type": "text", "text": "Please add fallback coverage."}],
                                        }
                                    ],
                                },
                            }
                        ]
                    },
                    "subtasks": [
                        {
                            "key": "PLAT-18",
                            "fields": {
                                "summary": "Add stream tests",
                                "status": {"name": "To Do"},
                            },
                        }
                    ],
                },
            }
        ).encode("utf-8")
        self.status_code = status_code
        self.calls: list[dict[str, object]] = []

    def request(self, *, method: str, url: str, headers: dict[str, str], body: bytes | None):
        self.calls.append(
            {
                "method": method,
                "url": url,
                "headers": headers,
                "body": body,
            }
        )
        return self.status_code, self.response_body


def test_jira_issue_read_tool_reads_issue_and_audits() -> None:
    session = Mock()
    transport = RecordingTransport()
    document_id = uuid4()

    class TestableJiraIssueReadTool(JiraIssueReadTool):
        def _load_authorized_issue(self, **kwargs) -> AuthorizedJiraIssue:
            return AuthorizedJiraIssue(
                connector_id=uuid4(),
                document_id=document_id,
                external_id="PLAT-17",
                title="Retry orchestration hardening",
                source_url="https://jira.example.com/browse/PLAT-17",
                connector_config={"base_url": "https://jira.example.com"},
                credential_auth_kind="oauth",
                credential_env_ref="env:JIRA_TOKEN",
            )

    tool = TestableJiraIssueReadTool(
        session=session,
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=transport,
    )
    actor = make_actor()

    result = tool.read_issue(
        document_id=document_id,
        principal_ids=("group:platform",),
        actor=actor,
        request_id="req-jira-tool-1",
        citation_index=2,
        query="What is the latest retry work?",
    )

    assert result.tool_name == "jira_read_issue"
    assert "Structured Jira evidence:" in result.content
    assert "Issue key: PLAT-17" in result.content
    assert "Summary: Retry orchestration hardening" in result.content
    assert "Status: In Progress" in result.content
    assert "Assignee: Alex Example" in result.content
    assert "Labels: platform, reliability" in result.content
    assert "Description excerpt:" in result.content
    assert "Recent comments (up to 5):" in result.content
    assert "Please add fallback coverage." in result.content
    assert "Subtasks (up to 8):" in result.content
    assert "PLAT-18 - Add stream tests - To Do" in result.content
    transport_call = transport.calls[0]
    assert transport_call["method"] == "GET"
    assert transport_call["url"] == "https://jira.example.com/rest/api/3/issue/PLAT-17"
    headers = cast(dict[str, str], transport_call["headers"])
    assert headers["Authorization"] == "Bearer jira-token"
    audit_event = session.add.call_args.args[0]
    assert audit_event.event_name == "chat.tool_call.executed"
    metadata = cast(dict[str, object], audit_event.metadata_json)
    assert metadata["tool_name"] == "jira_read_issue"
    assert metadata["document_id"] == str(document_id)


def test_jira_issue_read_tool_execute_returns_structured_result() -> None:
    session = Mock()
    transport = RecordingTransport()
    document_id = uuid4()

    class TestableJiraIssueReadTool(JiraIssueReadTool):
        def _load_authorized_issue(self, **kwargs) -> AuthorizedJiraIssue:
            return AuthorizedJiraIssue(
                connector_id=uuid4(),
                document_id=document_id,
                external_id="PLAT-17",
                title="Retry orchestration hardening",
                source_url="https://jira.example.com/browse/PLAT-17",
                connector_config={"base_url": "https://jira.example.com"},
                credential_auth_kind="oauth",
                credential_env_ref="env:JIRA_TOKEN",
            )

    tool = TestableJiraIssueReadTool(
        session=session,
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=transport,
    )
    actor = make_actor(principal_ids=["group:platform"])

    result = tool.execute(
        actor=actor,
        request_id="req-jira-tool-2",
        query="What is the latest retry work?",
        arguments={"document_id": str(document_id), "citation_index": 3},
    )

    assert result.document_id == document_id
    assert result.title == "Retry orchestration hardening"
    assert result.source_url == "https://jira.example.com/browse/PLAT-17"
    assert result.live_context is not None
    assert result.live_context.citation_indices == (3,)
    assert result.result_summary == "Read live Jira issue content for Retry orchestration hardening."


def test_jira_issue_read_tool_persists_rotated_refresh_tokens(monkeypatch) -> None:
    session = Mock()
    transport = RecordingTransport()
    connector_id = uuid4()
    document_id = uuid4()
    credential = SimpleNamespace(
        connector_id=connector_id,
        auth_kind="oauth_refresh_token",
        env_ref=None,
        value="refresh-token-123",
        rotated_at=None,
    )
    session.execute.return_value.scalar_one_or_none.return_value = credential

    class TestableJiraIssueReadTool(JiraIssueReadTool):
        def _load_authorized_issue(self, **kwargs) -> AuthorizedJiraIssue:
            return AuthorizedJiraIssue(
                connector_id=connector_id,
                document_id=document_id,
                external_id="PLAT-17",
                title="Retry orchestration hardening",
                source_url="https://jira.example.com/browse/PLAT-17",
                connector_config={"base_url": "https://jira.example.com"},
                credential_auth_kind="oauth_refresh_token",
                credential_env_ref=None,
                credential_value="refresh-token-123",
            )

    monkeypatch.setattr(
        "data_genie_plugin_jira.api.oauth_credentials.refresh_jira_access_token",
        lambda **_: SimpleNamespace(
            access_token="access-token-123",
            refresh_token="refresh-token-456",
            access_token_expires_at=datetime.now(tz=UTC),
        ),
    )
    monkeypatch.setattr(
        "data_genie_plugin_jira.api.tools.read.build_jira_oauth_api_base_url",
        lambda **_: "https://api.atlassian.com/ex/jira/cloud-123",
    )

    tool = TestableJiraIssueReadTool(
        session=session,
        secret_resolver=StaticSecretResolver({}),
        transport=transport,
    )
    actor = make_actor()

    result = tool.read_issue(
        document_id=document_id,
        principal_ids=("group:platform",),
        actor=actor,
        request_id="req-jira-tool-3",
        citation_index=1,
        query="What changed?",
    )

    assert result.tool_name == "jira_read_issue"
    assert credential.env_ref is None
    assert credential.value == "refresh-token-456"
    assert credential.rotated_at is not None
    headers = cast(dict[str, str], transport.calls[0]["headers"])
    assert headers["Authorization"] == "Bearer access-token-123"


def test_jira_write_action_tool_returns_generic_approval_preview_payload() -> None:
    approval_service = Mock()
    approval_service.create_chat_tool_approval.return_value = {
        "id": "approval-1",
        "status": "pending",
        "source_url": "https://jira.example.com/browse/PLAT-17",
        "request_payload_json": {
            "issue_key": "PLAT-17",
            "operations": [
                {"type": "comment", "comment_body": "Starting this next."},
                {"type": "transition", "transition_name": "In Progress"},
            ],
        },
    }
    actor = make_actor()

    result = JiraWriteActionTool(approval_service=approval_service).execute(
        actor=actor,
        request_id="req-jira-tool-write-1",
        query="please update the issue",
        arguments={
            "issue_key": "PLAT-17",
            "operations": [
                {"type": "comment", "comment_body": "Starting this next."},
                {"type": "transition", "transition_name": "In Progress"},
            ],
        },
    )

    assert result.approval_id == "approval-1"
    assert result.display_payload is not None
    preview = cast(dict[str, object], result.display_payload)["approval_preview"]
    preview_payload = cast(dict[str, object], preview)
    assert preview_payload["target_value"] == "PLAT-17"
    assert preview_payload["target_url"] == "https://jira.example.com/browse/PLAT-17"
    assert preview_payload["request_payload"] == {
        "issue_key": "PLAT-17",
        "operations": [
            {"type": "comment", "comment_body": "Starting this next."},
            {"type": "transition", "transition_name": "In Progress"},
        ],
    }
    assert preview_payload["operations"] == [
        {
            "id": "comment:0",
            "type": "comment",
            "value": "Starting this next.",
            "editable": True,
            "payload": {"type": "comment", "comment_body": "Starting this next."},
        },
        {
            "id": "transition:1",
            "type": "transition",
            "value": "In Progress",
            "editable": False,
            "payload": {"type": "transition", "transition_name": "In Progress"},
        },
    ]


def test_load_authorized_issue_uses_jira_acl_authorizer(monkeypatch) -> None:
    session = Mock()
    tool = JiraIssueReadTool(
        session=session,
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=RecordingTransport(),
    )
    connector_id = uuid4()
    document_id = uuid4()
    connector = SimpleNamespace(
        id=connector_id,
        connector_type="jira",
        config_json={"base_url": "https://jira.example.com"},
    )
    credential = SimpleNamespace(auth_kind="oauth", env_ref="env:JIRA_TOKEN", value=None)
    source_document = SimpleNamespace(
        id=document_id,
        connector_id=connector_id,
        external_id="PLAT-17",
        title="Retry orchestration hardening",
        source_url="https://jira.example.com/browse/PLAT-17",
        status=DocumentStatus.ACTIVE,
        metadata_json={"jira_acl": {"is_complete": True, "browse_holders": []}},
    )
    first_result = Mock()
    first_result.first.return_value = (source_document, connector)
    credential_result = Mock()
    credential_result.scalar_one_or_none.return_value = credential
    second_result = Mock()
    second_result.all.return_value = []
    session.execute.side_effect = [first_result, credential_result, second_result]

    monkeypatch.setattr(
        "data_genie_plugin_jira.api.tools.read.JiraAclAuthorizer.evaluate",
        lambda self, **kwargs: SimpleNamespace(allowed=True, reason_code="allowed_native_acl", mode="enforced"),
    )

    issue = tool._load_authorized_issue(
        document_id=document_id,
        actor=make_actor(),
        principal_ids=("group:platform",),
    )

    assert issue.document_id == document_id
    assert issue.connector_id == connector_id
    assert issue.external_id == "PLAT-17"


def test_load_authorized_issue_fails_closed_when_jira_acl_denies(monkeypatch) -> None:
    session = Mock()
    tool = JiraIssueReadTool(
        session=session,
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=RecordingTransport(),
    )
    connector_id = uuid4()
    document_id = uuid4()
    connector = SimpleNamespace(
        id=connector_id,
        connector_type="jira",
        config_json={"base_url": "https://jira.example.com"},
    )
    credential = SimpleNamespace(auth_kind="oauth", env_ref="env:JIRA_TOKEN", value=None)
    source_document = SimpleNamespace(
        id=document_id,
        connector_id=connector_id,
        external_id="PLAT-99",
        title="Restricted issue",
        source_url="https://jira.example.com/browse/PLAT-99",
        status=DocumentStatus.ACTIVE,
        metadata_json={"jira_acl": {"is_complete": True, "browse_holders": []}},
    )
    first_result = Mock()
    first_result.first.return_value = (source_document, connector)
    credential_result = Mock()
    credential_result.scalar_one_or_none.return_value = credential
    second_result = Mock()
    second_result.all.return_value = []
    session.execute.side_effect = [first_result, credential_result, second_result]

    monkeypatch.setattr(
        "data_genie_plugin_jira.api.tools.read.JiraAclAuthorizer.evaluate",
        lambda self, **kwargs: SimpleNamespace(allowed=False, reason_code="jira_acl_denied", mode="enforced"),
    )

    with pytest.raises(ValueError) as exc_info:
        tool._load_authorized_issue(
            document_id=document_id,
            actor=make_actor(),
            principal_ids=("group:platform",),
        )

    assert str(exc_info.value) == "Authorized Jira issue was not found."


def test_jira_issue_read_tool_supports_env_backed_base_url_and_stored_token(monkeypatch) -> None:
    monkeypatch.setenv("DATA_GENIE_TEST_JIRA_BASE_URL", "https://jira.example.com")

    tool = JiraIssueReadTool(
        session=Mock(),
        secret_resolver=StaticSecretResolver({}),
        transport=RecordingTransport(),
    )

    access_token, api_base_url = tool._resolve_access_token_and_base_url(
        AuthorizedJiraIssue(
            connector_id=uuid4(),
            document_id=uuid4(),
            external_id="PLAT-17",
            title="Retry orchestration hardening",
            source_url="https://jira.example.com/browse/PLAT-17",
            connector_config={"base_url": "env:DATA_GENIE_TEST_JIRA_BASE_URL"},
            credential_auth_kind="oauth",
            credential_env_ref=None,
            credential_value="stored-access-token",
        )
    )

    assert access_token == "stored-access-token"
    assert api_base_url == "https://jira.example.com"


def test_load_authorized_issue_allows_legacy_principal_fallback(monkeypatch) -> None:
    session = Mock()
    tool = JiraIssueReadTool(
        session=session,
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=RecordingTransport(),
    )
    connector_id = uuid4()
    document_id = uuid4()
    connector = SimpleNamespace(
        id=connector_id,
        connector_type="jira",
        config_json={"base_url": "https://jira.example.com"},
    )
    credential = SimpleNamespace(auth_kind="oauth", env_ref="env:JIRA_TOKEN", value=None)
    source_document = SimpleNamespace(
        id=document_id,
        connector_id=connector_id,
        external_id="PLAT-42",
        title="Legacy-authorized issue",
        source_url="https://jira.example.com/browse/PLAT-42",
        status=DocumentStatus.ACTIVE,
        metadata_json={"jira_acl": {"is_complete": True, "browse_holders": []}},
    )
    first_result = Mock()
    first_result.first.return_value = (source_document, connector)
    credential_result = Mock()
    credential_result.scalar_one_or_none.return_value = credential
    second_result = Mock()
    second_result.all.return_value = [(["group:legacy-platform"],)]
    session.execute.side_effect = [first_result, credential_result, second_result]

    monkeypatch.setattr(
        "data_genie_plugin_jira.api.tools.read.JiraAclAuthorizer.evaluate",
        lambda self, **kwargs: SimpleNamespace(allowed=False, reason_code="missing_identity_mapping", mode="enforced"),
    )

    issue = tool._load_authorized_issue(
        document_id=document_id,
        actor=make_actor(),
        principal_ids=("group:legacy-platform",),
    )

    assert issue.document_id == document_id
    assert issue.external_id == "PLAT-42"


def test_jira_issue_read_tool_loads_latest_connector_credential() -> None:
    session = Mock()
    tool = JiraIssueReadTool(
        session=session,
        secret_resolver=StaticSecretResolver({}),
        transport=RecordingTransport(),
    )
    connector_id = uuid4()
    latest_credential = SimpleNamespace(auth_kind="oauth", env_ref=None, value="token-123")
    session.execute.return_value.scalar_one_or_none.return_value = latest_credential

    credential = tool._load_latest_connector_credential(connector_id=connector_id)

    assert credential is latest_credential
    statement = session.execute.call_args.args[0]
    compiled = str(statement)
    assert "ORDER BY connector_credentials.created_at DESC" in compiled
    assert "LIMIT" in compiled


def test_jira_search_tool_forwards_actor_to_retrieval_service() -> None:
    hit = SimpleNamespace(
        document_id=uuid4(),
        chunk_id=uuid4(),
        connector_type="jira",
        title="Retry orchestration hardening",
        source_url="https://jira.example.com/browse/PLAT-17",
        citation_text="Retry orchestration hardening · chunk 1",
        snippet="Retry orchestration hardening for Jira sync.",
        score=88,
    )
    captured: dict[str, object] = {}

    class FakeRetrievalService:
        def retrieve_hits_with_debug(self, **kwargs):
            captured.update(kwargs)
            return [hit], {"candidate_counts": {"hits": 1}}

    tool = JiraSearchTool(retrieval_service=FakeRetrievalService())  # type: ignore[arg-type]
    actor = make_actor(principal_ids=["user:alex@example.com"])

    result = tool.execute(
        actor=actor,
        request_id="req-jira-search-1",
        query="retry orchestration",
        arguments={"limit": 3, "lexical_enabled": False},
    )

    assert captured["actor"] is actor
    assert captured["principal_ids"] == ["user:alex@example.com"]
    assert captured["connector_types"] == ["jira"]
    assert captured["lexical_enabled"] is False
    assert result.result_summary == "Found 1 authorized Jira search results."
    assert result.search_results[0]["title"] == "Retry orchestration hardening"


def test_jira_write_action_tool_creates_pending_approval() -> None:
    approval_service = Mock()
    approval_service.create_chat_tool_approval.return_value = {
        "id": "approval-123",
        "status": "pending",
        "source_url": "https://jira.example.com/browse/PLAT-17",
        "request_payload_json": {"issue_key": "PLAT-17", "operations": [{"type": "comment", "comment_body": "Please ship this."}]},
    }
    tool = JiraWriteActionTool(approval_service=approval_service)
    actor = make_actor()

    result = tool.execute(
        actor=actor,
        request_id="req-jira-write-tool",
        query="Comment on PLAT-17",
        arguments={
            "tool_name": "jira_update_issue",
            "session_id": str(uuid4()),
            "issue_key": "PLAT-17",
            "operations": [{"type": "comment", "comment_body": "Please ship this."}],
        },
    )

    assert result.approval_id == "approval-123"
    assert result.approval_status == "pending"
    assert result.source_url == "https://jira.example.com/browse/PLAT-17"
    approval_service.create_chat_tool_approval.assert_called_once()
