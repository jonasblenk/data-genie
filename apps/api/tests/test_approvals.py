from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, cast
from unittest.mock import Mock
from uuid import uuid4

from fastapi.testclient import TestClient

from app.api.routes.approvals import approval_service_dependency
from data_genie_plugin_jira.api.approval import _read_connector_base_url
from app.approvals.service import ApprovalService
from app.approvals.secrets import SecretResolver
from app.approvals.transport import UrlLibHttpTransport
from app.auth.service import CurrentActor
from app.db.session import get_db_session
from data_genie_plugin_base import ConnectorType
from app.db.models import (
    ActionApproval,
    ApprovalStatus,
    Connector,
    ConnectorCredential,
    ConnectorStatus,
    ConnectorUserOAuthCredential,
)
from fastapi import HTTPException
from app.main import app


class StaticSecretResolver(SecretResolver):
    def __init__(self, secrets: dict[str, str]) -> None:
        self.secrets = secrets

    def resolve(self, env_ref: str) -> str:
        return self.secrets[env_ref]


def test_read_connector_base_url_supports_env_reference(monkeypatch) -> None:
    monkeypatch.setenv("DATA_GENIE_TEST_JIRA_BASE_URL", "https://jira.example.com/")

    connector = Connector(
        id=uuid4(),
        connector_type="jira",
        name="Platform Jira",
        status=ConnectorStatus.ACTIVE,
        config_json={"base_url": "env:DATA_GENIE_TEST_JIRA_BASE_URL"},
        created_by_user_id=None,
    )

    assert _read_connector_base_url(connector) == "https://jira.example.com"


class FakeTransport(UrlLibHttpTransport):
    def __init__(
        self,
        *,
        status_code: int = 201,
        body: bytes | None = None,
        responses: list[tuple[int, bytes | None]] | None = None,
    ) -> None:
        self.status_code = status_code
        self.body = body or b'{"id":"20001"}'
        self.responses = list(responses or [])
        self.calls: list[dict[str, object]] = []

    def request(self, *, method: str, url: str, headers: dict[str, str], body: bytes | None):
        self.calls.append(
            {
                "method": method,
                "url": url,
                "headers": headers,
                "body": body.decode("utf-8") if body else None,
            }
        )
        if self.responses:
            next_status, next_body = self.responses.pop(0)
            return next_status, next_body or b""
        return self.status_code, self.body


class ScalarResult:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value

    def scalars(self):
        return self

    def all(self):
        return self.value


class FakeSession:
    def __init__(self) -> None:
        self.connector_id = uuid4()
        self.requested_by_user_id = uuid4()
        self.approved_by_user_id = uuid4()
        self.connector = Connector(
            id=self.connector_id,
            connector_type="jira",
            name="Platform Jira",
            status=ConnectorStatus.ACTIVE,
            config_json={"base_url": "https://jira.example.com"},
            created_by_user_id=None,
        )
        self.credential = ConnectorCredential(
            id=uuid4(),
            connector_id=self.connector_id,
            auth_kind="oauth",
            secret_ref="env:JIRA_TOKEN",
            created_at=datetime.now(tz=UTC),
        )
        self.user_credential: ConnectorUserOAuthCredential | None = ConnectorUserOAuthCredential(
            id=uuid4(),
            connector_id=self.connector_id,
            user_id=self.requested_by_user_id,
            provider="jira",
            resource_url="https://jira.example.com",
            cloud_id="cloud-123",
            external_account_id="jira-account-123",
            display_name="Alex Example",
            email="alex@example.com",
            scopes_json=["read:jira-work", "write:jira-work"],
            refresh_token="user-refresh-token",
            status="connected",
            last_verified_at=datetime.now(tz=UTC),
            last_error=None,
            revoked_at=None,
        )
        self.approval = ActionApproval(
            id=uuid4(),
            session_id=None,
            requested_by_user_id=self.requested_by_user_id,
            status=ApprovalStatus.PENDING,
            tool_name="jira_update_issue",
            request_payload_json={
                "connector_id": str(self.connector_id),
                "issue_key": "PLAT-17",
                "operations": [{"type": "comment", "comment_body": "Please ship this."}],
            },
            result_payload_json={},
            approved_by_user_id=None,
            approved_at=None,
            executed_at=None,
            error_message=None,
            created_at=datetime.now(tz=UTC),
        )
        self.approvals = [self.approval]
        self.audit_events: list[object] = []

    def add(self, value) -> None:
        if isinstance(value, ActionApproval) and value not in self.approvals:
            self.approvals.insert(0, value)
        else:
            self.audit_events.append(value)

    def commit(self) -> None:
        return None

    def refresh(self, _value) -> None:
        return None

    def get(self, model, object_id):
        if model is Connector and object_id == self.connector_id:
            return self.connector
        if model is ActionApproval and object_id == self.approval.id:
            return self.approval
        return None

    def execute(self, statement):
        rendered = str(statement)
        if "FROM connectors" in rendered:
            return ScalarResult([self.connector])
        if "connector_user_oauth_credentials" in rendered:
            return ScalarResult(self.user_credential)
        if "connector_credentials" in rendered:
            return ScalarResult(self.credential)
        if "action_approvals" in rendered:
            return ScalarResult(self.approvals)
        raise AssertionError(f"Unexpected statement: {rendered}")


def _build_actor(
    user_id,
    *,
    email: str = "alex@example.com",
    display_name: str = "Alex Example",
    is_admin: bool = True,
    principal_ids: list[str] | None = None,
) -> CurrentActor:
    return CurrentActor(
        email=email,
        display_name=display_name,
        identity_provider="development",
        is_admin=is_admin,
        is_auditor=False,
        principal_ids=principal_ids or ["user:alex@example.com", "group:platform"],
        user_id=user_id,
    )


class FakeApprovalService:
    def __init__(self) -> None:
        now = datetime.now(tz=UTC)
        self.approval_id = uuid4()
        self.calls: list[dict[str, object]] = []
        self.record = {
            "id": str(self.approval_id),
            "session_id": None,
            "requested_by_user_id": None,
            "status": "pending",
            "tool_name": "jira_update_issue",
            "request_payload_json": {
                "issue_key": "PLAT-17",
                "operations": [{"type": "comment", "comment_body": "Ship it."}],
            },
            "result_payload_json": {},
            "approved_by_user_id": None,
            "approved_at": None,
            "executed_at": None,
            "error_message": None,
            "created_at": now,
        }

    def list_approvals(self, *, actor):
        self.calls.append({"fn": "list", "actor": actor.email})
        return [self.record]

    def list_approval_connectors(self, *, actor):
        self.calls.append({"fn": "connectors", "actor": actor.email})
        return [
            {
                "id": str(uuid4()),
                "plugin_id": "jira",
                "plugin_label": "Jira",
                "name": "Platform Jira",
                "status": "active",
                "has_credentials": True,
            }
        ]

    def create_approval(self, **kwargs):
        self.calls.append({"fn": "create", **kwargs})
        return self.record

    def approve(self, **kwargs):
        self.calls.append({"fn": "approve", **kwargs})
        return {**self.record, "status": "approved", "approved_at": datetime.now(tz=UTC)}

    def reject(self, **kwargs):
        self.calls.append({"fn": "reject", **kwargs})
        return {**self.record, "status": "rejected", "error_message": kwargs.get("reason")}

    def execute(self, **kwargs):
        self.calls.append({"fn": "execute", **kwargs})
        return {**self.record, "status": "executed", "executed_at": datetime.now(tz=UTC)}


def authenticated_headers() -> dict[str, str]:
    return {
        "X-Data-Genie-User": "alex@example.com",
        "X-Data-Genie-Name": "Alex Example",
        "X-Data-Genie-Principals": "alex@example.com,group:platform",
    }


def test_approval_routes_use_service_dependency(monkeypatch) -> None:
    fake_service = FakeApprovalService()
    session = Mock()
    app.dependency_overrides[get_db_session] = lambda: session
    monkeypatch.setattr("app.auth.service.ensure_actor_persisted", lambda db_session, actor: actor)
    app.dependency_overrides[approval_service_dependency] = lambda: fake_service
    client = TestClient(app)

    try:
        list_response = client.get("/api/approvals", headers=authenticated_headers())
        connectors_response = client.get("/api/approvals/connectors", headers=authenticated_headers())
        create_response = client.post(
            "/api/approvals",
            headers=authenticated_headers(),
            json={
                "connector_id": str(uuid4()),
                "tool_name": "jira_update_issue",
                "request_payload": {
                    "issue_key": "PLAT-17",
                    "operations": [{"type": "comment", "comment_body": "Ship it."}],
                },
            },
        )
        approve_response = client.post(
            f"/api/approvals/{fake_service.approval_id}/approve",
            headers=authenticated_headers(),
            json={"reason": "Looks good."},
        )
        reject_response = client.post(
            f"/api/approvals/{fake_service.approval_id}/reject",
            headers=authenticated_headers(),
            json={"reason": "Needs review."},
        )
        execute_response = client.post(
            f"/api/approvals/{fake_service.approval_id}/execute",
            headers=authenticated_headers(),
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        app.dependency_overrides.pop(approval_service_dependency, None)

    assert list_response.status_code == 200
    assert connectors_response.status_code == 200
    assert create_response.status_code == 201
    assert approve_response.status_code == 200
    assert reject_response.status_code == 200
    assert execute_response.status_code == 200
    assert approve_response.json()["status"] == "approved"
    assert reject_response.json()["status"] == "rejected"
    assert execute_response.json()["status"] == "executed"


def test_approval_list_route_persists_authenticated_actor(monkeypatch) -> None:
    persisted_calls: list[object] = []
    session = Mock()
    app.dependency_overrides[get_db_session] = lambda: session
    monkeypatch.setattr(
        "app.auth.service.ensure_actor_persisted",
        lambda db_session, actor: persisted_calls.append(actor) or actor,
    )
    fake_service = FakeApprovalService()
    app.dependency_overrides[approval_service_dependency] = lambda: fake_service
    client = TestClient(app)

    try:
        response = client.get("/api/approvals", headers=authenticated_headers())
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        app.dependency_overrides.pop(approval_service_dependency, None)

    assert response.status_code == 200
    assert len(persisted_calls) == 1
    session.commit.assert_called_once()


def test_approval_connectors_route_lists_jira_connectors(monkeypatch) -> None:
    session = Mock()
    app.dependency_overrides[get_db_session] = lambda: session
    monkeypatch.setattr("app.auth.service.ensure_actor_persisted", lambda db_session, actor: actor)
    fake_service = FakeApprovalService()
    app.dependency_overrides[approval_service_dependency] = lambda: fake_service
    client = TestClient(app)

    try:
        response = client.get("/api/approvals/connectors", headers=authenticated_headers())
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        app.dependency_overrides.pop(approval_service_dependency, None)

    assert response.status_code == 200
    payload = response.json()
    assert payload[0]["status"] == "active"
    assert payload[0]["has_credentials"] is True


def test_approval_mutation_routes_persist_authenticated_actor(monkeypatch) -> None:
    persisted_calls: list[object] = []
    session = Mock()
    app.dependency_overrides[get_db_session] = lambda: session
    monkeypatch.setattr(
        "app.auth.service.ensure_actor_persisted",
        lambda db_session, actor: persisted_calls.append(actor) or actor,
    )
    fake_service = FakeApprovalService()
    app.dependency_overrides[approval_service_dependency] = lambda: fake_service
    client = TestClient(app)

    try:
        create_response = client.post(
            "/api/approvals",
            headers=authenticated_headers(),
            json={
                "connector_id": str(uuid4()),
                "tool_name": "jira_update_issue",
                "request_payload": {
                    "issue_key": "PLAT-17",
                    "operations": [{"type": "comment", "comment_body": "Ship it."}],
                },
            },
        )
        approve_response = client.post(
            f"/api/approvals/{fake_service.approval_id}/approve",
            headers=authenticated_headers(),
            json={"reason": "Looks good."},
        )
        reject_response = client.post(
            f"/api/approvals/{fake_service.approval_id}/reject",
            headers=authenticated_headers(),
            json={"reason": "Needs review."},
        )
        execute_response = client.post(
            f"/api/approvals/{fake_service.approval_id}/execute",
            headers=authenticated_headers(),
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        app.dependency_overrides.pop(approval_service_dependency, None)

    assert create_response.status_code == 201
    assert approve_response.status_code == 200
    assert reject_response.status_code == 200
    assert execute_response.status_code == 200
    assert len(persisted_calls) == 4
    assert session.commit.call_count == 4


def test_approval_service_executes_jira_comment_once(monkeypatch) -> None:
    session = cast(Any, FakeSession())
    transport = FakeTransport()
    actor = _build_actor(session.approved_by_user_id)
    monkeypatch.setattr("app.approvals.service.ensure_actor_persisted", lambda _session, actor: actor)
    monkeypatch.setattr(
        "data_genie_plugin_jira.api.user_oauth_credentials.refresh_jira_access_token",
        lambda **_: type(
            "Bundle",
            (),
            {
                "access_token": "access-token-123",
                "refresh_token": "user-refresh-token",
                "access_token_expires_at": datetime.now(tz=UTC),
            },
        )(),
    )
    service = ApprovalService(
        session=session,
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=transport,
    )

    approved = service.approve(
        approval_id=session.approval.id,
        actor=actor,
        request_id="req-1",
        reason=None,
    )
    assert approved["status"] == "approved"

    executed = service.execute(
        approval_id=session.approval.id,
        actor=actor,
        request_id="req-2",
    )
    assert executed["status"] == "executed"
    assert transport.calls[0]["url"] == "https://api.atlassian.com/ex/jira/cloud-123/rest/api/3/issue/PLAT-17/comment"
    assert '"type": "doc"' in str(transport.calls[0]["body"])


def test_approval_service_uses_oauth_api_gateway_for_refresh_token_credentials(monkeypatch) -> None:
    session = cast(Any, FakeSession())
    session.user_credential.cloud_id = "cloud-123"
    transport = FakeTransport()
    actor = _build_actor(session.approved_by_user_id)
    monkeypatch.setattr("app.approvals.service.ensure_actor_persisted", lambda _session, actor: actor)
    monkeypatch.setattr(
        "data_genie_plugin_jira.api.user_oauth_credentials.refresh_jira_access_token",
        lambda **_: type(
            "Bundle",
            (),
            {
                "access_token": "access-token-123",
                "refresh_token": "user-refresh-token",
                "access_token_expires_at": datetime.now(tz=UTC),
            },
        )(),
    )
    service = ApprovalService(
        session=session,
        secret_resolver=StaticSecretResolver({}),
        transport=transport,
    )

    service.approve(
        approval_id=session.approval.id,
        actor=actor,
        request_id="req-1",
        reason=None,
    )
    executed = service.execute(
        approval_id=session.approval.id,
        actor=actor,
        request_id="req-2",
    )

    assert executed["status"] == "executed"
    assert transport.calls[0]["url"] == "https://api.atlassian.com/ex/jira/cloud-123/rest/api/3/issue/PLAT-17/comment"


def test_approval_service_persists_rotated_refresh_tokens(monkeypatch) -> None:
    session = cast(Any, FakeSession())
    transport = FakeTransport()
    actor = _build_actor(session.approved_by_user_id)
    monkeypatch.setattr("app.approvals.service.ensure_actor_persisted", lambda _session, actor: actor)
    monkeypatch.setattr(
        "data_genie_plugin_jira.api.user_oauth_credentials.refresh_jira_access_token",
        lambda **_: type(
            "Bundle",
            (),
            {
                "access_token": "access-token-123",
                "refresh_token": "refresh-token-456",
                "access_token_expires_at": datetime.now(tz=UTC),
            },
        )(),
    )
    service = ApprovalService(
        session=session,
        secret_resolver=StaticSecretResolver({}),
        transport=transport,
    )

    service.approve(
        approval_id=session.approval.id,
        actor=actor,
        request_id="req-1",
        reason=None,
    )
    executed = service.execute(
        approval_id=session.approval.id,
        actor=actor,
        request_id="req-2",
    )

    assert executed["status"] == "executed"
    assert session.user_credential.refresh_token == "refresh-token-456"
    assert session.user_credential.last_verified_at is not None


def test_approval_service_executes_single_transition_update(monkeypatch) -> None:
    session = cast(Any, FakeSession())
    session.approval.tool_name = "jira_update_issue"
    session.approval.request_payload_json = {
        "connector_id": str(session.connector_id),
        "issue_key": "PLAT-17",
        "operations": [{"type": "transition", "transition_name": "Done"}],
    }
    transport = FakeTransport(
        responses=[
            (200, b'{"transitions":[{"id":"31","name":"Done"},{"id":"41","name":"In Progress"}]}'),
            (204, b""),
        ]
    )
    actor = _build_actor(session.approved_by_user_id)
    monkeypatch.setattr("app.approvals.service.ensure_actor_persisted", lambda _session, actor: actor)
    monkeypatch.setattr(
        "data_genie_plugin_jira.api.user_oauth_credentials.refresh_jira_access_token",
        lambda **_: type(
            "Bundle",
            (),
            {
                "access_token": "access-token-123",
                "refresh_token": "user-refresh-token",
                "access_token_expires_at": datetime.now(tz=UTC),
            },
        )(),
    )
    service = ApprovalService(
        session=session,
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=transport,
    )

    approved = service.approve(
        approval_id=session.approval.id,
        actor=actor,
        request_id="req-transition-1",
        reason=None,
    )
    assert approved["status"] == "approved"

    executed = service.execute(
        approval_id=session.approval.id,
        actor=actor,
        request_id="req-transition-2",
    )
    assert executed["status"] == "executed"
    assert transport.calls[0]["method"] == "GET"
    assert transport.calls[0]["url"] == "https://api.atlassian.com/ex/jira/cloud-123/rest/api/3/issue/PLAT-17/transitions"
    assert transport.calls[1]["method"] == "POST"
    assert transport.calls[1]["url"] == "https://api.atlassian.com/ex/jira/cloud-123/rest/api/3/issue/PLAT-17/transitions"
    assert '"id": "31"' in str(transport.calls[1]["body"])
    result_payload = cast(dict[str, object], executed["result_payload_json"])
    assert result_payload["transition_name"] == "Done"
    assert result_payload["issue_url"] == "https://jira.example.com/browse/PLAT-17"


def test_approval_service_executes_multi_step_jira_update_in_order(monkeypatch) -> None:
    session = cast(Any, FakeSession())
    session.approval.tool_name = "jira_update_issue"
    session.approval.request_payload_json = {
        "connector_id": str(session.connector_id),
        "issue_key": "PLAT-17",
        "operations": [
            {"type": "comment", "comment_body": "Please ship this."},
            {"type": "transition", "transition_name": "Done"},
        ],
    }
    actor = _build_actor(session.requested_by_user_id, is_admin=False)
    monkeypatch.setattr("app.approvals.service.ensure_actor_persisted", lambda _session, actor: actor)
    monkeypatch.setattr(
        "data_genie_plugin_jira.api.approval.refresh_jira_user_oauth_credential",
        lambda **_: type(
            "TokenBundle",
            (),
            {
                "access_token": "jira-access-token",
            },
        )(),
    )
    transport = FakeTransport(
        responses=[
            (201, b'{"id":"20001"}'),
            (200, b'{"transitions":[{"id":"31","name":"Done"}]}'),
            (204, b""),
        ]
    )
    service = ApprovalService(
        session=session,
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=transport,
    )

    service.approve(
        approval_id=session.approval.id,
        actor=actor,
        request_id="req-multi-update-approve",
        reason=None,
    )
    executed = service.execute(
        approval_id=session.approval.id,
        actor=actor,
        request_id="req-multi-update-execute",
    )

    assert [call["method"] for call in transport.calls] == ["POST", "GET", "POST"]
    assert transport.calls[0]["url"] == "https://api.atlassian.com/ex/jira/cloud-123/rest/api/3/issue/PLAT-17/comment"
    assert transport.calls[2]["url"] == "https://api.atlassian.com/ex/jira/cloud-123/rest/api/3/issue/PLAT-17/transitions"
    result_payload = cast(dict[str, object], executed["result_payload_json"])
    assert result_payload["executed_actions"] == ["comment", "transition"]
    assert result_payload["transition_name"] == "Done"


def test_approval_service_executes_assign_and_edit_field_operations(monkeypatch) -> None:
    session = cast(Any, FakeSession())
    session.approval.tool_name = "jira_update_issue"
    session.approval.request_payload_json = {
        "connector_id": str(session.connector_id),
        "issue_key": "PLAT-17",
        "operations": [
            {"type": "assign", "account_id": "account-42"},
            {"type": "edit_fields", "fields": {"priority": {"name": "High"}, "labels": ["platform", "urgent"]}},
        ],
    }
    actor = _build_actor(session.requested_by_user_id, is_admin=False)
    monkeypatch.setattr("app.approvals.service.ensure_actor_persisted", lambda _session, actor: actor)
    monkeypatch.setattr(
        "data_genie_plugin_jira.api.approval.refresh_jira_user_oauth_credential",
        lambda **_: type("TokenBundle", (), {"access_token": "jira-access-token"})(),
    )
    transport = FakeTransport(
        responses=[
            (204, b""),
            (204, b""),
        ]
    )
    service = ApprovalService(
        session=session,
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=transport,
    )

    service.approve(
        approval_id=session.approval.id,
        actor=actor,
        request_id="req-assign-edit-approve",
        reason=None,
    )
    executed = service.execute(
        approval_id=session.approval.id,
        actor=actor,
        request_id="req-assign-edit-execute",
    )

    assert [call["method"] for call in transport.calls] == ["PUT", "PUT"]
    assert transport.calls[0]["url"] == "https://api.atlassian.com/ex/jira/cloud-123/rest/api/3/issue/PLAT-17/assignee"
    assert '"accountId": "account-42"' in str(transport.calls[0]["body"])
    assert transport.calls[1]["url"] == "https://api.atlassian.com/ex/jira/cloud-123/rest/api/3/issue/PLAT-17"
    assert '"priority"' in str(transport.calls[1]["body"])
    result_payload = cast(dict[str, object], executed["result_payload_json"])
    assert result_payload["executed_actions"] == ["assign", "edit_fields"]
    assert result_payload["assigned_account_id"] == "account-42"
    assert result_payload["updated_fields"] == {"priority": {"name": "High"}, "labels": ["platform", "urgent"]}


def test_approval_service_creates_single_transition_update_request(monkeypatch) -> None:
    session = cast(Any, FakeSession())
    actor = _build_actor(session.requested_by_user_id, is_admin=False)
    monkeypatch.setattr("app.approvals.service.ensure_actor_persisted", lambda _session, actor: actor)
    service = ApprovalService(
        session=session,
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=FakeTransport(),
    )

    approval = service.create_approval(
        connector_id=session.connector_id,
        tool_name="jira_update_issue",
        request_payload={"issue_key": "PLAT-17", "operations": [{"type": "transition", "transition_name": "Done"}]},
        actor=actor,
        request_id="req-transition-create",
    )

    assert approval["tool_name"] == "jira_update_issue"
    request_payload = cast(dict[str, object], approval["request_payload_json"])
    assert request_payload["operations"] == [{"type": "transition", "transition_name": "Done"}]


def test_approval_service_creates_multi_step_update_request(monkeypatch) -> None:
    session = cast(Any, FakeSession())
    actor = _build_actor(session.requested_by_user_id, is_admin=False)
    monkeypatch.setattr("app.approvals.service.ensure_actor_persisted", lambda _session, actor: actor)
    service = ApprovalService(
        session=session,
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=FakeTransport(),
    )

    approval = service.create_approval(
        connector_id=session.connector_id,
        tool_name="jira_update_issue",
        request_payload={
            "issue_key": "PLAT-17",
            "operations": [
                {"type": "comment", "comment_body": "Please ship this."},
                {"type": "transition", "transition_name": "Done"},
            ],
        },
        actor=actor,
        request_id="req-multi-update-create",
    )

    assert approval["tool_name"] == "jira_update_issue"
    request_payload = cast(dict[str, object], approval["request_payload_json"])
    assert request_payload["operations"] == [
        {"type": "comment", "comment_body": "Please ship this."},
        {"type": "transition", "transition_name": "Done"},
    ]


def test_approval_service_creates_assign_and_edit_field_request(monkeypatch) -> None:
    session = cast(Any, FakeSession())
    actor = _build_actor(session.requested_by_user_id, is_admin=False)
    monkeypatch.setattr("app.approvals.service.ensure_actor_persisted", lambda _session, actor: actor)
    service = ApprovalService(
        session=session,
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=FakeTransport(),
    )

    approval = service.create_approval(
        connector_id=session.connector_id,
        tool_name="jira_update_issue",
        request_payload={
            "issue_key": "PLAT-17",
            "operations": [
                {"type": "assign", "account_id": "account-42"},
                {"type": "edit_fields", "fields": {"summary": "Updated title"}},
            ],
        },
        actor=actor,
        request_id="req-assign-edit-create",
    )

    request_payload = cast(dict[str, object], approval["request_payload_json"])
    assert request_payload["operations"] == [
        {"type": "assign", "account_id": "account-42"},
        {"type": "edit_fields", "fields": {"summary": "Updated title"}},
    ]


def test_approval_service_create_chat_tool_approval_adds_source_url(monkeypatch) -> None:
    session = cast(Any, FakeSession())
    actor = _build_actor(session.requested_by_user_id, is_admin=False)
    monkeypatch.setattr("app.approvals.service.ensure_actor_persisted", lambda _session, current_actor: current_actor)
    service = ApprovalService(
        session=session,
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=FakeTransport(),
    )

    approval = service.create_chat_tool_approval(
        session_id=None,
        tool_name="jira_update_issue",
        request_payload={
            "issue_key": "PLAT-17",
            "operations": [{"type": "comment", "comment_body": "Please ship this."}],
        },
        actor=actor,
        request_id="req-chat-tool-approval-1",
    )

    assert approval["source_url"] == "https://jira.example.com/browse/PLAT-17"


def test_approval_service_creates_approval_without_user_jira_connection(monkeypatch) -> None:
    session = cast(Any, FakeSession())
    session.user_credential = None
    actor = _build_actor(session.requested_by_user_id, is_admin=False)
    monkeypatch.setattr("app.approvals.service.ensure_actor_persisted", lambda _session, actor: actor)
    service = ApprovalService(
        session=session,
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=FakeTransport(),
    )

    approval = service.create_approval(
        connector_id=session.connector_id,
        tool_name="jira_update_issue",
        request_payload={"issue_key": "PLAT-17", "operations": [{"type": "comment", "comment_body": "Please ship this."}]},
        actor=actor,
        request_id="req-create-without-user-auth",
    )

    assert approval["status"] == "pending"
    request_payload = cast(dict[str, object], approval["request_payload_json"])
    assert request_payload["issue_key"] == "PLAT-17"


def test_approval_service_rejects_non_requester_decisions(monkeypatch) -> None:
    session = cast(Any, FakeSession())
    actor = _build_actor(
        uuid4(),
        email="other@example.com",
        display_name="Other Example",
        is_admin=False,
        principal_ids=["user:other@example.com"],
    )
    monkeypatch.setattr("app.approvals.service.ensure_actor_persisted", lambda _session, current_actor: current_actor)
    service = ApprovalService(
        session=session,
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=FakeTransport(),
    )

    try:
        service.approve(
            approval_id=session.approval.id,
            actor=actor,
            request_id="req-forbidden",
            reason=None,
        )
    except HTTPException as exc:
        assert exc.status_code == 403
        assert exc.detail == "You may only manage approvals that you requested."
    else:
        raise AssertionError("Expected requester-only approval guard to reject non-requester actor.")
