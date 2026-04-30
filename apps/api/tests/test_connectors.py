from __future__ import annotations
# pyright: reportArgumentType=false, reportAttributeAccessIssue=false, reportGeneralTypeIssues=false, reportIndexIssue=false

import io
from datetime import UTC, datetime
from datetime import timedelta
import json
from types import SimpleNamespace
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlparse
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.auth.service import CurrentActor, require_persisted_admin_actor
from app.config import Settings
from app.api.routes.connectors import connector_service_dependency
from data_genie_plugin_jira.api.capabilities import probe_jira_acl_capabilities
from data_genie_plugin_jira.api.helpers import find_jira_user_by_email, resolve_jira_access_token_and_api_base_url
from data_genie_plugin_jira.api.oauth import JiraOAuthTokenBundle, build_jira_oauth_authorization_url, verify_jira_oauth_state
from data_genie_plugin_jira.api.oauth_credentials import refresh_jira_connector_credential
from data_genie_plugin_jira.api.user_oauth_credentials import refresh_jira_user_oauth_credential
from data_genie_plugin_google_drive.api.config import (
    google_drive_scope_changed,
    normalize_google_drive_connector_config,
)
from app.db.session import get_db_session
from app.connectors.service import ConnectorService
from app.db.models import ConnectorCredential, ConnectorStatus, ConnectorUserOAuthCredential, SyncJob, SyncJobStatus
from data_genie_plugin_base import ConnectorType
from app.main import app


class FakeConnectorService:
    def __init__(self) -> None:
        self.connector_id = uuid4()
        self.job_id = uuid4()
        self.created_at = datetime.now(tz=UTC)
        self.last_trigger_worker_drain_kwargs: dict[str, object] | None = None
        self.last_enqueue_sync_kwargs: dict[str, object] | None = None
        self.last_cancel_sync_job_kwargs: dict[str, object] | None = None
        self.last_add_google_drive_folder_kwargs: dict[str, object] | None = None
        self.last_remove_google_drive_folder_kwargs: dict[str, object] | None = None
        self.last_enqueue_google_drive_folder_sync_kwargs: dict[str, object] | None = None

    def list_catalog(self):
        return [
            {
                "plugin_id": "jira",
                "connector_type": "jira",
                "label": "Jira",
                "supports_rag": True,
                "supports_mcp_actions": True,
                "status": "first-wave",
                "supported_auth_kinds": ["oauth"],
                "config_fields": [],
                "auth": {"kind": "oauth", "connect_label": "Connect Jira", "reconnect_label": "Reconnect Jira", "connect_after_create": True},
                "actions": [],
                "resources": [],
                "extra": {},
            }
        ]

    def list_connectors(self):
        return [
            {
                "id": self.connector_id,
                "connector_type": "jira",
                "plugin_id": "jira",
                "name": "Platform Jira",
                "status": ConnectorStatus.ACTIVE,
                "config_json": {"project_keys": ["PLAT"]},
                "created_by_user_id": None,
                "has_credentials": True,
                "credential": {
                    "auth_kind": "oauth",
                    "env_ref": None,
                    "has_value": True,
                    "created_at": self.created_at,
                    "rotated_at": self.created_at,
                },
                "health": {
                    "sync_state_cursor_token": "cursor-123",
                    "sync_state_source_cursor": {
                        "kind": "jira.issue_search_cursor",
                        "updated_after": "cursor-123",
                        "last_issue_id": "10001",
                        "last_issue_key": "PLAT-1",
                    },
                    "last_success_at": self.created_at,
                    "last_failure_at": None,
                    "last_failure_message": None,
                    "last_completed_job_status": SyncJobStatus.SUCCEEDED,
                    "queued_job_count": 1,
                    "running_job_count": 0,
                    "backlog_job_count": 1,
                    "oldest_backlog_job_at": self.created_at,
                    "oldest_backlog_age_minutes": 75,
                    "backlog_age_band": "aging",
                    "consecutive_failure_count": 0,
                    "attention_reasons": ["aging_backlog"],
                    "is_healthy": False,
                },
                "latest_sync_job": {
                    "id": self.job_id,
                    "connector_id": self.connector_id,
                    "status": SyncJobStatus.SUCCEEDED,
                    "triggered_by_user_id": None,
                    "cursor_token": "cursor-123",
                    "stats_json": {"document_count": 4, "chunk_count": 12},
                    "error_message": None,
                    "started_at": self.created_at,
                    "finished_at": self.created_at,
                    "created_at": self.created_at,
                },
                "created_at": self.created_at,
                "updated_at": self.created_at,
            }
        ]

    def create_connector(self, **_: object):
        return self.list_connectors()[0]

    def get_connector(self, connector_id):
        assert connector_id == self.connector_id
        return self.list_connectors()[0]

    def update_connector(self, connector_id, **_: object):
        assert connector_id == self.connector_id
        return self.list_connectors()[0]

    def enqueue_sync(self, **_: object):
        self.last_enqueue_sync_kwargs = dict(_)
        return {
            "id": self.job_id,
            "connector_id": self.connector_id,
            "status": SyncJobStatus.QUEUED,
            "triggered_by_user_id": None,
            "cursor_token": None,
            "stats_json": {"trigger": "manual", "full_sync": _.get("full_sync", False)},
            "error_message": None,
            "started_at": None,
            "finished_at": None,
            "created_at": self.created_at,
        }

    def add_google_drive_folder(self, **_: object):
        self.last_add_google_drive_folder_kwargs = dict(_)
        connector = self.list_connectors()[0]
        connector["config_json"] = {"folder_ids": ["folder-123"]}
        return {"connector": connector, "sync_job": None}

    def cancel_sync_job(self, **_: object):
        self.last_cancel_sync_job_kwargs = dict(_)
        return {
            "id": self.job_id,
            "connector_id": self.connector_id,
            "status": SyncJobStatus.RUNNING,
            "triggered_by_user_id": None,
            "cursor_token": None,
            "stats_json": {
                "trigger": "manual",
                "cancel_requested_at": self.created_at.isoformat(),
            },
            "error_message": None,
            "started_at": self.created_at,
            "finished_at": None,
            "created_at": self.created_at,
            "display_status": "stopping",
            "is_stale": False,
            "last_progress_at": self.created_at,
            "progress_document_count": 0,
            "progress_chunk_count": 0,
            "progress_processed_batch_count": 0,
            "progress_phase": "fetching",
            "progress_message": "Stop requested",
        }

    def list_google_drive_folders(self, connector_id):
        assert connector_id == self.connector_id
        return [
            {
                "folder_id": "folder-123",
                "name": "Product Docs",
                "web_view_link": "https://drive.google.com/drive/folders/folder-123",
                "drive_id": "drive-001",
            }
        ]

    def remove_google_drive_folder(self, **_: object):
        self.last_remove_google_drive_folder_kwargs = dict(_)
        connector = self.list_connectors()[0]
        connector["config_json"] = {"folder_ids": []}
        return {"connector": connector, "sync_job": self.enqueue_sync(full_sync=True)}

    def enqueue_google_drive_folder_sync(self, **_: object):
        self.last_enqueue_google_drive_folder_sync_kwargs = dict(_)
        return self.enqueue_sync(full_sync=False)

    def list_connector_plugin_resource(self, *, connector_id, plugin_id, resource_key):
        assert connector_id == self.connector_id
        assert plugin_id == "google_drive"
        assert resource_key == "folders"
        return self.list_google_drive_folders(connector_id)

    def run_connector_plugin_action(self, *, connector_id, plugin_id, action_key, payload, actor, request_id):
        assert connector_id == self.connector_id
        assert plugin_id == "google_drive"
        assert actor.email == "admin@example.com"
        assert request_id
        folder_id = payload["folder_id"]
        if action_key == "add-folder":
            return self.add_google_drive_folder(
                connector_id=connector_id,
                folder_id=folder_id,
                actor=actor,
                request_id=request_id,
            )
        if action_key == "remove-folder":
            return self.remove_google_drive_folder(
                connector_id=connector_id,
                folder_id=folder_id,
                actor=actor,
                request_id=request_id,
            )
        if action_key == "sync-folder":
            return self.enqueue_google_drive_folder_sync(
                connector_id=connector_id,
                folder_id=folder_id,
                actor=actor,
                request_id=request_id,
            )
        raise AssertionError(f"Unexpected action_key: {action_key}")

    def list_sync_jobs(self, connector_id):
        assert connector_id == self.connector_id
        return [self.enqueue_sync()]

    def list_worker_drains(self):
        return [
            {
                "id": uuid4(),
                "event_name": "worker.drain.completed",
                "severity": "warning",
                "request_id": "worker-drain:req-1",
                "target_id": "worker-drain:req-1",
                "metadata_json": {
                    "max_runs": 2,
                    "processed_runs": 2,
                    "succeeded_runs": 1,
                    "failed_runs": 1,
                    "claimed_job_count": 2,
                    "max_runs_reached": True,
                    "duration_seconds": 2.5,
                    "claimed_job_ids": ["job-1", "job-2"],
                    "processed_connector_types": ["jira", "google_drive"],
                },
                "summary": {
                    "max_runs": 2,
                    "processed_runs": 2,
                    "succeeded_runs": 1,
                    "failed_runs": 1,
                    "claimed_job_count": 2,
                    "claimed_job_ids": ["job-1", "job-2"],
                    "processed_connector_types": ["jira", "google_drive"],
                    "max_runs_reached": True,
                    "duration_seconds": 2.5,
                    "started_at": self.created_at,
                    "completed_at": self.created_at,
                    "failed_at": None,
                    "requeued_stale_job_ids": [],
                    "stale_running_job_timeout_minutes": 10,
                    "error": None,
                },
                "created_at": self.created_at,
            }
        ]

    def get_operations_summary(self):
        return {
            "total_connectors": 1,
            "healthy_connectors": 0,
            "unhealthy_connectors": 1,
            "connectors_with_backlog": 1,
            "connectors_with_running_jobs": 0,
            "connectors_with_consecutive_failures": 0,
            "stalled_connectors": 0,
            "recent_warning_drains": 1,
            "recent_failed_drains": 0,
            "most_recent_drain_at": self.created_at,
            "attention_connectors": [
                {
                    "connector_id": self.connector_id,
                    "name": "Platform Jira",
                    "plugin_id": "jira",
                    "connector_type": "jira",
                    "status": ConnectorStatus.ACTIVE,
                    "attention_reasons": ["aging_backlog"],
                    "backlog_age_band": "aging",
                    "oldest_backlog_age_minutes": 75,
                    "consecutive_failure_count": 0,
                    "latest_sync_job_status": SyncJobStatus.SUCCEEDED,
                }
            ],
        }

    def trigger_worker_drain(self, **_: object):
        self.last_trigger_worker_drain_kwargs = _
        return {
            "max_runs": 1,
            "processed_runs": 1,
            "succeeded_runs": 1,
            "failed_runs": 0,
            "total_document_count": 4,
            "total_chunk_count": 12,
            "idle_polls": 0,
            "last_job_status": "succeeded",
            "last_job_id": "job-1",
            "claimed_job_count": 1,
            "claimed_job_ids": ["job-1"],
            "processed_connector_types": ["jira"],
            "max_runs_reached": True,
            "duration_seconds": 0.5,
            "started_at": self.created_at,
            "completed_at": self.created_at,
            "failed_at": None,
            "requeued_stale_job_ids": ["job-stale-1"],
            "stale_running_job_timeout_minutes": 10,
            "error": None,
        }


class ScalarOneOrNoneResult:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value


class AllResult:
    def __init__(self, values):
        self.values = values

    def scalars(self):
        return self

    def all(self):
        return self.values


class ScalarsResult:
    def __init__(self, values):
        self.values = values

    def scalars(self):
        return self

    def all(self):
        return self.values


class FakeHttpResponse:
    def __init__(self, payload: dict[str, object]) -> None:
        self.payload = payload

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def admin_headers() -> dict[str, str]:
    return {
        "X-Data-Genie-User": "admin@example.com",
        "X-Data-Genie-Name": "Admin Example",
        "X-Data-Genie-Admin": "true",
        "X-Data-Genie-Principals": "admin@example.com,group:platform-admins",
    }


def build_admin_actor() -> CurrentActor:
    return CurrentActor(
        email="admin@example.com",
        display_name="Admin Example",
        identity_provider="development",
        is_admin=True,
        is_auditor=False,
        principal_ids=["admin@example.com", "group:platform-admins"],
    )


@pytest.mark.parametrize(
    ("method", "path", "json_body", "assert_response"),
    [
        (
            "get",
            "/api/connectors",
            None,
            lambda response, service, persisted_calls, session: (
                response.status_code == 200 and len(persisted_calls) == 1 and session.commit.called
            ),
        ),
        (
            "post",
            "/api/connectors/operations/drain",
            {"max_runs": 1},
            lambda response, service, persisted_calls, session: (
                response.status_code == 200
                and response.json()["event_name"] == "worker.drain.requested"
                and response.json()["metadata_json"]["requeue_stale_running_jobs"] is False
                and response.json()["summary"]["processed_runs"] == 1
                and response.json()["summary"]["claimed_job_count"] == 1
                and response.json()["summary"]["requeued_stale_job_ids"] == ["job-stale-1"]
                and response.json()["summary"]["stale_running_job_timeout_minutes"] == 10
                and service.last_trigger_worker_drain_kwargs is not None
                and service.last_trigger_worker_drain_kwargs["max_runs"] == 1
                and service.last_trigger_worker_drain_kwargs["requeue_stale_running_jobs"] is False
                and service.last_trigger_worker_drain_kwargs["request_id"] == response.json()["request_id"]
                and service.last_trigger_worker_drain_kwargs["actor"].email == "admin@example.com"
                and service.last_trigger_worker_drain_kwargs["actor"].is_admin is True
            ),
        ),
        (
            "post",
            f"/api/connectors/{{connector_id}}/jobs/{{job_id}}/cancel",
            None,
            lambda response, service, persisted_calls, session: (
                response.status_code == 200
                and response.json()["display_status"] == "stopping"
                and service.last_cancel_sync_job_kwargs is not None
                and service.last_cancel_sync_job_kwargs["connector_id"] == service.connector_id
                and service.last_cancel_sync_job_kwargs["job_id"] == service.job_id
                and service.last_cancel_sync_job_kwargs["actor"].email == "admin@example.com"
                and session.commit.called
            ),
        ),
    ],
)
def test_connector_routes_use_service_dependency(
    monkeypatch,
    method: str,
    path: str,
    json_body: dict[str, object] | None,
    assert_response,
) -> None:
    persisted_calls: list[CurrentActor] = []
    session = Mock()
    app.dependency_overrides[get_db_session] = lambda: session
    monkeypatch.setattr(
        "app.auth.service.ensure_actor_persisted",
        lambda db_session, actor: persisted_calls.append(actor) or actor,
    )
    fake_service = FakeConnectorService()
    app.dependency_overrides[connector_service_dependency] = lambda: fake_service
    client = TestClient(app)
    resolved_path = path.format(connector_id=fake_service.connector_id, job_id=fake_service.job_id)

    try:
        response = client.request(method=method, url=resolved_path, headers=admin_headers(), json=json_body)
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        app.dependency_overrides.pop(connector_service_dependency, None)

    assert assert_response(response, fake_service, persisted_calls, session)


def test_create_connector_assigns_created_by_user_id(monkeypatch) -> None:
    persisted_user_id = uuid4()
    session = Mock()
    service = ConnectorService(session=session)
    captured: dict[str, object] = {}

    def fake_ensure_actor_persisted(_session, actor):
        assert _session is session
        actor.user_id = persisted_user_id
        return actor

    def fake_serialize_connector(_self, connector):
        captured["connector"] = connector
        return {
            "id": connector.id,
            "connector_type": connector.connector_type,
            "plugin_id": connector.connector_type,
            "name": connector.name,
            "status": connector.status,
            "config_json": connector.config_json,
            "created_by_user_id": connector.created_by_user_id,
            "has_credentials": True,
            "credential": {
                "auth_kind": "oauth",
                "env_ref": "projects/test/secrets/jira-oauth",
                "has_value": False,
                "created_at": datetime.now(tz=UTC),
                "rotated_at": None,
            },
            "health": {
                "sync_state_cursor_token": None,
                "sync_state_source_cursor": None,
                "last_success_at": None,
                "last_failure_at": None,
                "last_failure_message": None,
                "last_completed_job_status": None,
                "queued_job_count": 0,
                "running_job_count": 0,
                "backlog_job_count": 0,
                "oldest_backlog_job_at": None,
                "oldest_backlog_age_minutes": None,
                "backlog_age_band": None,
                "consecutive_failure_count": 0,
                "attention_reasons": [],
                "is_healthy": False,
            },
            "latest_sync_job": None,
            "created_at": datetime.now(tz=UTC),
            "updated_at": datetime.now(tz=UTC),
        }

    monkeypatch.setattr("app.connectors.service.ensure_actor_persisted", fake_ensure_actor_persisted)
    monkeypatch.setattr(ConnectorService, "_serialize_connector", fake_serialize_connector)

    connector = service.create_connector(
        plugin_id="jira",
        name="Platform Jira",
        config_json={"project_keys": ["PLAT"]},
        credential={"auth_kind": "oauth", "value": "projects/test/secrets/jira-oauth"},
        actor=build_admin_actor(),
        request_id="req-test",
    )

    created_connector = captured["connector"]
    assert created_connector.created_by_user_id == persisted_user_id
    assert connector["created_by_user_id"] == persisted_user_id


def test_create_google_drive_connector_accepts_service_account_credentials(monkeypatch) -> None:
    session = Mock()
    service = ConnectorService(session=session)
    captured: dict[str, object] = {}

    def fake_ensure_actor_persisted(_session, actor):
        assert _session is session
        actor.user_id = uuid4()
        return actor

    def fake_serialize_connector(_self, connector):
        captured["connector"] = connector
        return {
            "id": connector.id,
            "connector_type": connector.connector_type,
            "plugin_id": connector.connector_type,
            "name": connector.name,
            "status": connector.status,
            "config_json": connector.config_json,
            "created_by_user_id": connector.created_by_user_id,
            "has_credentials": True,
            "credential": {
                "auth_kind": "service_account",
                "env_ref": None,
                "has_value": True,
                "created_at": datetime.now(tz=UTC),
                "rotated_at": None,
            },
            "health": {
                "sync_state_cursor_token": None,
                "sync_state_source_cursor": None,
                "last_success_at": None,
                "last_failure_at": None,
                "last_failure_message": None,
                "last_completed_job_status": None,
                "queued_job_count": 0,
                "running_job_count": 0,
                "backlog_job_count": 0,
                "oldest_backlog_job_at": None,
                "oldest_backlog_age_minutes": None,
                "backlog_age_band": None,
                "consecutive_failure_count": 0,
                "attention_reasons": [],
                "is_healthy": False,
            },
            "latest_sync_job": None,
            "created_at": datetime.now(tz=UTC),
            "updated_at": datetime.now(tz=UTC),
        }

    monkeypatch.setattr("app.connectors.service.ensure_actor_persisted", fake_ensure_actor_persisted)
    monkeypatch.setattr(ConnectorService, "_serialize_connector", fake_serialize_connector)

    connector = service.create_connector(
        plugin_id="google_drive",
        name="Shared Drive Docs",
        config_json={
            "drive_id": "drive-001",
            "delegated_user_email": "reader@example.com",
        },
        credential={
            "auth_kind": "service_account",
            "value": "projects/test/secrets/google-drive-service-account",
        },
        actor=build_admin_actor(),
        request_id="req-test",
    )

    created_credential = next(
        call.args[0]
        for call in session.add.call_args_list
        if isinstance(call.args[0], ConnectorCredential)
    )
    assert connector["credential"]["auth_kind"] == "service_account"
    assert created_credential.env_ref is None
    assert created_credential.value == "projects/test/secrets/google-drive-service-account"
    assert captured["connector"].config_json == {
        "drive_id": "drive-001",
        "delegated_user_email": "reader@example.com",
    }


def test_create_google_drive_connector_rejects_missing_credentials() -> None:
    session = Mock()
    service = ConnectorService(session=session)

    with pytest.raises(HTTPException) as exc_info:
        service.create_connector(
            plugin_id="google_drive",
            name="Shared Drive Docs",
            config_json={"drive_id": "drive-001", "delegated_user_email": "reader@example.com"},
            credential=None,
            actor=build_admin_actor(),
            request_id="req-test",
        )

    assert exc_info.value.detail == "Google Drive connectors require service_account credentials."


def test_create_google_drive_connector_rejects_missing_delegated_user_email(monkeypatch) -> None:
    session = Mock()
    service = ConnectorService(session=session)

    def fake_ensure_actor_persisted(_session, actor):
        assert _session is session
        actor.user_id = uuid4()
        return actor

    monkeypatch.setattr("app.connectors.service.ensure_actor_persisted", fake_ensure_actor_persisted)

    with pytest.raises(HTTPException) as exc_info:
        service.create_connector(
            plugin_id="google_drive",
            name="Shared Drive Docs",
            config_json={"drive_id": "drive-001"},
            credential={
                "auth_kind": "service_account",
                "value": "projects/test/secrets/google-drive-service-account",
            },
            actor=build_admin_actor(),
            request_id="req-test",
        )

    assert exc_info.value.detail == "Google Drive connectors require delegated_user_email."


def test_create_google_drive_connector_rejects_oauth_refresh_token_credentials(monkeypatch) -> None:
    session = Mock()
    service = ConnectorService(session=session)

    def fake_ensure_actor_persisted(_session, actor):
        assert _session is session
        actor.user_id = uuid4()
        return actor

    monkeypatch.setattr("app.connectors.service.ensure_actor_persisted", fake_ensure_actor_persisted)

    with pytest.raises(HTTPException) as exc_info:
        service.create_connector(
            plugin_id="google_drive",
            name="Shared Drive Docs",
            config_json={"drive_id": "drive-001", "delegated_user_email": "reader@example.com"},
            credential={
                "auth_kind": "oauth_refresh_token",
                "value": "refresh-token-123",
            },
            actor=build_admin_actor(),
            request_id="req-test",
        )

    assert "does not support auth_kind" in exc_info.value.detail


def test_create_connector_rejects_unsupported_auth_kind() -> None:
    service = ConnectorService(session=Mock())

    with pytest.raises(HTTPException) as exc_info:
        service.create_connector(
            plugin_id="jira",
            name="Platform Jira",
            config_json={"project_keys": ["PLAT"]},
            credential={"auth_kind": "service_account", "env_ref": "projects/test/secrets/jira-auth"},
            actor=build_admin_actor(),
            request_id="req-test",
        )

    assert "does not support auth_kind" in exc_info.value.detail


def test_update_connector_rotates_credentials_and_updates_config(monkeypatch) -> None:
    connector_id = uuid4()
    session = Mock()
    service = ConnectorService(session=session)
    connector = Mock(
        id=connector_id,
        connector_type="jira",
        name="Platform Jira",
        config_json={"project_keys": ["PLAT"]},
    )
    credential = Mock(
        auth_kind="oauth",
        env_ref="projects/test/secrets/jira-oauth",
        value=None,
        rotated_at=None,
    )
    captured: dict[str, object] = {}

    def fake_ensure_actor_persisted(_session, actor):
        assert _session is session
        actor.user_id = uuid4()
        return actor

    def fake_get_connector_model(_self, requested_id):
        assert requested_id == connector_id
        return connector

    def fake_get_connector_credential_model(_self, requested_id):
        assert requested_id == connector_id
        return credential

    def fake_serialize_connector(_self, connector_model):
        captured["connector"] = connector_model
        captured["credential"] = credential
        return {
            "id": connector_model.id,
            "connector_type": "jira",
            "plugin_id": "jira",
            "name": connector_model.name,
            "status": ConnectorStatus.ACTIVE,
            "config_json": connector_model.config_json,
            "created_by_user_id": None,
            "has_credentials": True,
            "credential": {
                "auth_kind": credential.auth_kind,
                "env_ref": credential.env_ref,
                "has_value": bool(credential.value),
                "created_at": datetime.now(tz=UTC),
                "rotated_at": credential.rotated_at,
            },
            "health": {
                "sync_state_cursor_token": None,
                "sync_state_source_cursor": None,
                "last_success_at": None,
                "last_failure_at": None,
                "last_failure_message": None,
                "last_completed_job_status": None,
                "queued_job_count": 0,
                "running_job_count": 0,
                "backlog_job_count": 0,
                "oldest_backlog_job_at": None,
                "oldest_backlog_age_minutes": None,
                "backlog_age_band": None,
                "consecutive_failure_count": 0,
                "attention_reasons": [],
                "is_healthy": False,
            },
            "latest_sync_job": None,
            "created_at": datetime.now(tz=UTC),
            "updated_at": datetime.now(tz=UTC),
        }

    monkeypatch.setattr("app.connectors.service.ensure_actor_persisted", fake_ensure_actor_persisted)
    monkeypatch.setattr(ConnectorService, "_get_connector_model", fake_get_connector_model)
    monkeypatch.setattr(
        ConnectorService,
        "_get_connector_credential_model",
        fake_get_connector_credential_model,
    )
    monkeypatch.setattr(
        "data_genie_plugin_jira.api.service.probe_jira_acl_capabilities",
        lambda **kwargs: {"mode": "partial_fail_closed", "can_read_groups": False},
    )
    monkeypatch.setattr(ConnectorService, "_serialize_connector", fake_serialize_connector)

    updated_connector = service.update_connector(
        connector_id=connector_id,
        name="Platform Jira Cloud",
        config_json={"project_keys": ["PLAT", "OPS"]},
        credential={"auth_kind": "oauth", "value": "projects/test/secrets/jira-oauth-v2"},
        actor=build_admin_actor(),
        request_id="req-test",
    )

    assert captured["connector"].name == "Platform Jira Cloud"
    assert captured["connector"].config_json == {
        "project_keys": ["PLAT", "OPS"],
        "jira_acl_capabilities": {"mode": "partial_fail_closed", "can_read_groups": False},
    }
    assert captured["credential"].env_ref is None
    assert captured["credential"].value == "projects/test/secrets/jira-oauth-v2"
    assert captured["credential"].rotated_at is not None
    assert updated_connector["credential"]["rotated_at"] is not None
    session.commit.assert_called_once()


def test_update_google_drive_connector_preserves_folder_sync_state_when_scope_changes(monkeypatch) -> None:
    connector_id = uuid4()
    session = Mock()
    service = ConnectorService(session=session)
    connector = Mock(
        id=connector_id,
        connector_type="google_drive",
        name="Workspace Drive",
        config_json={
            "drive_id": "drive-001",
            "delegated_user_email": "reader-old@example.com",
            "folder_ids": ["folder-123"],
            "sync_state": {
                "cursor_token": "cursor-1",
                "source_cursor": {"kind": "google_drive.change_token", "folder_ids": ["folder-123"]},
            },
        },
    )
    captured: dict[str, object] = {}

    def fake_ensure_actor_persisted(_session, actor):
        actor.user_id = uuid4()
        return actor

    monkeypatch.setattr("app.connectors.service.ensure_actor_persisted", fake_ensure_actor_persisted)
    monkeypatch.setattr(ConnectorService, "_get_connector_model", lambda _self, requested_id: connector)
    monkeypatch.setattr(ConnectorService, "_get_connector_credential_model", lambda _self, requested_id: None)
    def fake_serialize_connector(_self, connector_model):
        captured["config_json"] = connector_model.config_json
        return {
            "id": connector_model.id,
            "connector_type": connector_model.connector_type,
            "plugin_id": connector_model.connector_type,
            "name": connector_model.name,
            "status": ConnectorStatus.ACTIVE,
            "config_json": connector_model.config_json,
            "created_by_user_id": None,
            "has_credentials": False,
            "credential": None,
            "health": {
                "sync_state_cursor_token": None,
                "sync_state_source_cursor": None,
                "last_success_at": None,
                "last_failure_at": None,
                "last_failure_message": None,
                "last_completed_job_status": None,
                "queued_job_count": 0,
                "running_job_count": 0,
                "backlog_job_count": 0,
                "oldest_backlog_job_at": None,
                "oldest_backlog_age_minutes": None,
                "backlog_age_band": None,
                "consecutive_failure_count": 0,
                "attention_reasons": [],
                "is_healthy": True,
            },
            "latest_sync_job": None,
            "created_at": datetime.now(tz=UTC),
            "updated_at": datetime.now(tz=UTC),
        }

    monkeypatch.setattr(ConnectorService, "_serialize_connector", fake_serialize_connector)

    service.update_connector(
        connector_id=connector_id,
        name=None,
        config_json={
            "drive_id": "drive-001",
            "delegated_user_email": "reader-new@example.com",
            "folder_ids": ["folder-123", "folder-456"],
        },
        credential=None,
        actor=build_admin_actor(),
        request_id="req-drive-scope-change",
    )

    assert captured["config_json"]["drive_id"] == "drive-001"
    assert captured["config_json"]["delegated_user_email"] == "reader-new@example.com"
    assert captured["config_json"]["folder_ids"] == ["folder-123", "folder-456"]
    assert captured["config_json"]["sync_state"]["cursor_token"] == "cursor-1"
    assert captured["config_json"]["sync_state"]["source_cursor"] == {
        "kind": "google_drive.change_token",
        "folder_ids": ["folder-123"],
    }
    assert captured["config_json"]["sync_state"]["google_drive"] == {
        "scope_version": 2,
        "folder_cursors": {
            "folder-123": {
                "cursor_token": None,
                "source_cursor": None,
                "updated_at": None,
                "last_sync_mode": "never",
                "origin": "none",
                "status": "needs_backfill",
                "scope_version": 2,
            },
            "folder-456": {
                "cursor_token": None,
                "source_cursor": None,
                "updated_at": None,
                "last_sync_mode": "never",
                "origin": "none",
                "status": "needs_backfill",
                "scope_version": 2,
            },
        },
    }
    session.commit.assert_called_once()


def test_normalize_google_drive_connector_config_preserves_env_references(monkeypatch) -> None:
    monkeypatch.setenv("DATA_GENIE_TEST_DRIVE_ID", "drive-001")
    monkeypatch.setenv("DATA_GENIE_TEST_DELEGATED_EMAIL", "reader@example.com")
    monkeypatch.setenv("DATA_GENIE_TEST_FOLDER_IDS", "folder-123,folder-456")

    normalized = normalize_google_drive_connector_config(
        {
            "drive_id": "env:DATA_GENIE_TEST_DRIVE_ID",
            "delegated_user_email": "env:DATA_GENIE_TEST_DELEGATED_EMAIL",
            "folder_ids": "env:DATA_GENIE_TEST_FOLDER_IDS",
        }
    )

    assert normalized == {
        "drive_id": "env:DATA_GENIE_TEST_DRIVE_ID",
        "delegated_user_email": "env:DATA_GENIE_TEST_DELEGATED_EMAIL",
        "folder_ids": "env:DATA_GENIE_TEST_FOLDER_IDS",
    }


def test_google_drive_scope_changed_resolves_env_references(monkeypatch) -> None:
    monkeypatch.setenv("DATA_GENIE_TEST_DRIVE_ID_A", "drive-001")
    monkeypatch.setenv("DATA_GENIE_TEST_DRIVE_ID_B", "drive-001")
    monkeypatch.setenv("DATA_GENIE_TEST_DELEGATED_A", "reader@example.com")
    monkeypatch.setenv("DATA_GENIE_TEST_DELEGATED_B", "reader@example.com")
    monkeypatch.setenv("DATA_GENIE_TEST_FOLDER_IDS_A", "folder-123,folder-456")
    monkeypatch.setenv("DATA_GENIE_TEST_FOLDER_IDS_B", "folder-123,folder-456")

    changed = google_drive_scope_changed(
        {
            "drive_id": "env:DATA_GENIE_TEST_DRIVE_ID_A",
            "delegated_user_email": "env:DATA_GENIE_TEST_DELEGATED_A",
            "folder_ids": "env:DATA_GENIE_TEST_FOLDER_IDS_A",
        },
        {
            "drive_id": "env:DATA_GENIE_TEST_DRIVE_ID_B",
            "delegated_user_email": "env:DATA_GENIE_TEST_DELEGATED_B",
            "folder_ids": "env:DATA_GENIE_TEST_FOLDER_IDS_B",
        },
    )

    assert changed is False


def test_enqueue_sync_assigns_triggered_by_user_id(monkeypatch) -> None:
    connector_id = uuid4()
    persisted_user_id = uuid4()
    session = Mock()
    service = ConnectorService(session=session)
    connector = Mock(id=connector_id)
    captured: dict[str, object] = {}

    def fake_ensure_actor_persisted(_session, actor):
        assert _session is session
        actor.user_id = persisted_user_id
        return actor

    def fake_get_connector_model(_self, requested_id):
        assert requested_id == connector_id
        return connector

    def fake_serialize_sync_job(_self, job):
        captured["job"] = job
        return {
            "id": job.id,
            "connector_id": job.connector_id,
            "status": job.status,
            "triggered_by_user_id": job.triggered_by_user_id,
            "cursor_token": job.cursor_token,
            "stats_json": job.stats_json,
            "error_message": job.error_message,
            "started_at": job.started_at,
            "finished_at": job.finished_at,
            "created_at": datetime.now(tz=UTC),
            "display_status": job.status.value,
            "is_stale": False,
            "last_progress_at": None,
            "progress_document_count": 0,
            "progress_chunk_count": 0,
            "progress_processed_batch_count": 0,
            "progress_phase": None,
            "progress_message": None,
        }

    monkeypatch.setattr("app.connectors.service.ensure_actor_persisted", fake_ensure_actor_persisted)
    monkeypatch.setattr(ConnectorService, "_get_connector_model", fake_get_connector_model)
    monkeypatch.setattr(ConnectorService, "_serialize_sync_job", fake_serialize_sync_job)

    sync_job = service.enqueue_sync(
        connector_id=connector_id,
        cursor_token="cursor-123",
        full_sync=False,
        actor=build_admin_actor(),
        request_id="req-test",
    )

    created_job = captured["job"]
    assert created_job.triggered_by_user_id == persisted_user_id
    assert sync_job["triggered_by_user_id"] == persisted_user_id


def test_cancel_sync_job_cancels_queued_job_immediately(monkeypatch) -> None:
    connector_id = uuid4()
    job_id = uuid4()
    persisted_user_id = uuid4()
    session = Mock()
    service = ConnectorService(session=session)
    job = SyncJob(
        id=job_id,
        connector_id=connector_id,
        status=SyncJobStatus.QUEUED,
        triggered_by_user_id=None,
        cursor_token=None,
        stats_json={"trigger": "manual"},
        error_message=None,
        started_at=None,
        finished_at=None,
    )
    job.created_at = datetime.now(tz=UTC)

    def fake_ensure_actor_persisted(_session, actor):
        assert _session is session
        actor.user_id = persisted_user_id
        return actor

    monkeypatch.setattr("app.connectors.service.ensure_actor_persisted", fake_ensure_actor_persisted)
    monkeypatch.setattr(ConnectorService, "_get_connector_model", lambda _self, requested_id: Mock(id=requested_id))
    monkeypatch.setattr(
        ConnectorService,
        "_get_connector_sync_job_model",
        lambda _self, *, connector_id, job_id, with_for_update=False: job,
    )

    result = service.cancel_sync_job(
        connector_id=connector_id,
        job_id=job_id,
        actor=build_admin_actor(),
        request_id="req-cancel-queued",
    )

    assert job.status == SyncJobStatus.CANCELLED
    assert job.finished_at is not None
    assert job.stats_json["cancel_requested_by"] == "admin@example.com"
    assert job.stats_json["cancelled_at"]
    assert result["status"] == SyncJobStatus.CANCELLED
    assert result["display_status"] == "cancelled"
    assert session.commit.called


def test_cancel_sync_job_marks_running_job_as_stopping(monkeypatch) -> None:
    connector_id = uuid4()
    job_id = uuid4()
    persisted_user_id = uuid4()
    session = Mock()
    service = ConnectorService(session=session)
    now = datetime.now(tz=UTC)
    job = SyncJob(
        id=job_id,
        connector_id=connector_id,
        status=SyncJobStatus.RUNNING,
        triggered_by_user_id=None,
        cursor_token=None,
        stats_json={
            "trigger": "manual",
            "last_progress_at": now.isoformat(),
            "progress": {"phase": "fetching", "message": "Fetching source data"},
        },
        error_message=None,
        started_at=now,
        finished_at=None,
    )
    job.created_at = now

    def fake_ensure_actor_persisted(_session, actor):
        assert _session is session
        actor.user_id = persisted_user_id
        return actor

    monkeypatch.setattr("app.connectors.service.ensure_actor_persisted", fake_ensure_actor_persisted)
    monkeypatch.setattr(ConnectorService, "_get_connector_model", lambda _self, requested_id: Mock(id=requested_id))
    monkeypatch.setattr(
        ConnectorService,
        "_get_connector_sync_job_model",
        lambda _self, *, connector_id, job_id, with_for_update=False: job,
    )

    result = service.cancel_sync_job(
        connector_id=connector_id,
        job_id=job_id,
        actor=build_admin_actor(),
        request_id="req-cancel-running",
    )

    assert job.status == SyncJobStatus.RUNNING
    assert job.finished_at is None
    assert job.stats_json["cancel_requested_by"] == "admin@example.com"
    assert job.stats_json["cancel_requested_at"]
    assert result["status"] == SyncJobStatus.RUNNING
    assert result["display_status"] == "stopping"
    assert session.commit.called


def test_sync_connector_plugin_identity_persists_jira_identity_and_groups(monkeypatch) -> None:
    connector_id = uuid4()
    persisted_user_id = uuid4()
    session = Mock()
    service = ConnectorService(session=session)
    connector = Mock(id=connector_id, connector_type="jira")
    credential = Mock()
    added_objects: list[object] = []

    def fake_ensure_actor_persisted(_session, actor):
        assert _session is session
        actor.user_id = persisted_user_id
        return actor

    monkeypatch.setattr("data_genie_plugin_jira.api.service.ensure_actor_persisted", fake_ensure_actor_persisted)
    monkeypatch.setattr(ConnectorService, "_get_connector_model", lambda _self, requested_id: connector)
    monkeypatch.setattr(ConnectorService, "_get_connector_credential_model", lambda _self, requested_id: credential)
    monkeypatch.setattr(
        "data_genie_plugin_jira.api.service.resolve_jira_access_token_and_api_base_url",
        lambda **kwargs: ("token-123", "https://jira.example.com"),
    )
    monkeypatch.setattr(
        "data_genie_plugin_jira.api.service.find_jira_user_by_email",
        lambda **kwargs: {
            "accountId": "jira-account-123",
            "displayName": "Alex Example",
            "emailAddress": "alex@example.com",
        },
    )
    monkeypatch.setattr(
        "data_genie_plugin_jira.api.service.list_jira_user_groups",
        lambda **kwargs: [
            {"groupId": "jira-group-1", "name": "jira-engineering"},
            {"groupId": "jira-group-2", "name": "jira-admins"},
        ],
    )
    session.execute.side_effect = [ScalarOneOrNoneResult(None), Mock()]
    session.add.side_effect = lambda instance: added_objects.append(instance)

    result = service.sync_connector_plugin_identity(
        plugin_id="jira",
        connector_id=connector_id,
        actor=CurrentActor(
            email="alex@example.com",
            display_name="Alex Example",
            identity_provider="development",
            is_admin=False,
            is_auditor=False,
            principal_ids=["user:alex@example.com"],
        ),
        request_id="req-jira-identity",
    )

    assert result["connector_id"] == connector_id
    assert result["user_id"] == persisted_user_id
    assert result["identity_kind"] == "jira_account"
    assert result["external_user_id"] == "jira-account-123"
    assert result["external_email"] == "alex@example.com"
    assert result["display_name"] == "Alex Example"
    assert result["metadata_json"] == {
        "lookup_strategy": "email_exact",
        "lookup_email": "alex@example.com",
    }
    assert [principal["external_principal_id"] for principal in result["principals"]] == [
        "jira-group-1",
        "jira-group-2",
    ]
    assert [principal["display_name"] for principal in result["principals"]] == [
        "jira-engineering",
        "jira-admins",
    ]
    assert session.flush.called
    assert session.commit.called
    assert any(type(instance).__name__ == "ConnectorActorIdentity" for instance in added_objects)
    assert sum(1 for instance in added_objects if type(instance).__name__ == "ConnectorActorPrincipal") == 2
    assert any(
        type(instance).__name__ == "AuditEvent" and instance.event_name == "connector.jira_identity_synced"
        for instance in added_objects
    )


def test_sync_connector_plugin_identity_rejects_missing_jira_credentials(monkeypatch) -> None:
    connector_id = uuid4()
    session = Mock()
    service = ConnectorService(session=session)
    connector = Mock(id=connector_id, connector_type="jira")

    monkeypatch.setattr(ConnectorService, "_get_connector_model", lambda _self, requested_id: connector)
    monkeypatch.setattr(ConnectorService, "_get_connector_credential_model", lambda _self, requested_id: None)

    with pytest.raises(HTTPException) as exc_info:
        service.sync_connector_plugin_identity(
            plugin_id="jira",
            connector_id=connector_id,
            actor=build_admin_actor(),
            request_id="req-jira-identity",
        )

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "Jira connector credentials are required."
    session.commit.assert_not_called()


def test_sync_connector_plugin_identity_rejects_when_no_matching_jira_user_exists(monkeypatch) -> None:
    connector_id = uuid4()
    persisted_user_id = uuid4()
    session = Mock()
    service = ConnectorService(session=session)
    connector = Mock(id=connector_id, connector_type="jira")
    credential = Mock()

    def fake_ensure_actor_persisted(_session, actor):
        assert _session is session
        actor.user_id = persisted_user_id
        return actor

    monkeypatch.setattr("data_genie_plugin_jira.api.service.ensure_actor_persisted", fake_ensure_actor_persisted)
    monkeypatch.setattr(ConnectorService, "_get_connector_model", lambda _self, requested_id: connector)
    monkeypatch.setattr(ConnectorService, "_get_connector_credential_model", lambda _self, requested_id: credential)
    monkeypatch.setattr(
        "data_genie_plugin_jira.api.service.resolve_jira_access_token_and_api_base_url",
        lambda **kwargs: ("token-123", "https://jira.example.com"),
    )
    monkeypatch.setattr(
        "data_genie_plugin_jira.api.service.find_jira_user_by_email",
        lambda **kwargs: None,
    )

    with pytest.raises(HTTPException) as exc_info:
        service.sync_connector_plugin_identity(
            plugin_id="jira",
            connector_id=connector_id,
            actor=CurrentActor(
                email="alex@example.com",
                display_name="Alex Example",
                identity_provider="development",
                is_admin=False,
                is_auditor=False,
                principal_ids=["user:alex@example.com"],
            ),
            request_id="req-jira-identity",
        )

    assert exc_info.value.status_code == 404
    assert "could not be resolved" in exc_info.value.detail
    session.commit.assert_not_called()


def test_sync_connector_plugin_identity_propagates_jira_group_lookup_failure(monkeypatch) -> None:
    connector_id = uuid4()
    persisted_user_id = uuid4()
    session = Mock()
    service = ConnectorService(session=session)
    connector = Mock(id=connector_id, connector_type="jira")
    credential = Mock()

    def fake_ensure_actor_persisted(_session, actor):
        assert _session is session
        actor.user_id = persisted_user_id
        return actor

    monkeypatch.setattr("data_genie_plugin_jira.api.service.ensure_actor_persisted", fake_ensure_actor_persisted)
    monkeypatch.setattr(ConnectorService, "_get_connector_model", lambda _self, requested_id: connector)
    monkeypatch.setattr(ConnectorService, "_get_connector_credential_model", lambda _self, requested_id: credential)
    monkeypatch.setattr(
        "data_genie_plugin_jira.api.service.resolve_jira_access_token_and_api_base_url",
        lambda **kwargs: ("token-123", "https://jira.example.com"),
    )
    monkeypatch.setattr(
        "data_genie_plugin_jira.api.service.find_jira_user_by_email",
        lambda **kwargs: {
            "accountId": "jira-account-123",
            "displayName": "Alex Example",
            "emailAddress": "alex@example.com",
        },
    )

    def raise_group_lookup_failure(**kwargs):
        raise HTTPException(status_code=502, detail="Jira group lookup failed.")

    monkeypatch.setattr("data_genie_plugin_jira.api.service.list_jira_user_groups", raise_group_lookup_failure)
    session.execute.side_effect = [ScalarOneOrNoneResult(None)]

    with pytest.raises(HTTPException) as exc_info:
        service.sync_connector_plugin_identity(
            plugin_id="jira",
            connector_id=connector_id,
            actor=CurrentActor(
                email="alex@example.com",
                display_name="Alex Example",
                identity_provider="development",
                is_admin=False,
                is_auditor=False,
                principal_ids=["user:alex@example.com"],
            ),
            request_id="req-jira-identity",
        )

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail == "Jira group lookup failed."
    session.commit.assert_not_called()


def test_find_jira_user_by_email_surfaces_upstream_http_error_details(monkeypatch) -> None:
    def raise_http_error(*args, **kwargs):
        raise HTTPError(
            url="https://jira.example.com/rest/api/3/user/search?query=alex%40example.com",
            code=403,
            msg="Forbidden",
            hdrs=None,
            fp=io.BytesIO(b'{"errorMessages":["Missing Browse users and groups permission."]}'),
        )

    monkeypatch.setattr("data_genie_plugin_jira.api.helpers.urlopen", raise_http_error)

    with pytest.raises(HTTPException) as exc_info:
        find_jira_user_by_email(
            api_base_url="https://jira.example.com",
            access_token="token-123",
            email="alex@example.com",
            urlopen_fn=raise_http_error,
        )

    assert exc_info.value.status_code == 502
    assert "HTTP 403" in exc_info.value.detail
    assert "Browse users and groups" in exc_info.value.detail


def test_serialize_connector_includes_backlog_and_failure_streak() -> None:
    connector_id = uuid4()
    now = datetime.now(tz=UTC)
    stale_backlog_time = now - timedelta(hours=4)
    session = Mock()
    service = ConnectorService(session=session)
    connector = Mock(
        id=connector_id,
        connector_type="jira",
        name="Platform Jira",
        status=ConnectorStatus.ERROR,
        config_json={
            "project_keys": ["PLAT"],
            "jira_acl_capabilities": {
                "mode": "partial_fail_closed",
                "can_read_permission_schemes": True,
                "can_read_issue_security_schemes": False,
            },
            "sync_state": {
                "cursor_token": "cursor-123",
                "source_cursor": {
                    "kind": "jira.issue_search_cursor",
                    "updated_after": "cursor-123",
                    "last_issue_id": "10001",
                    "last_issue_key": "PLAT-1",
                },
            },
        },
        created_by_user_id=None,
        created_at=now,
        updated_at=now,
    )
    latest_sync_job = Mock(
        id=uuid4(),
        connector_id=connector_id,
        status=SyncJobStatus.RUNNING,
        triggered_by_user_id=None,
        cursor_token="cursor-123",
        stats_json={
            "trigger": "scheduled",
            "cursor_strategy": "change_token",
            "removed_document_count": 2,
            "fail_closed_removed_document_count": 1,
            "out_of_scope_count": 1,
            "ambiguous_scope_count": 1,
            "ambiguous_acl_count": 2,
            "acl_hidden_count": 1,
            "jira_acl_mode": "partial_fail_closed",
            "jira_acl_unresolved_holder_count": 2,
            "jira_acl_unresolved_holder_types": ["projectLead", "userCustomField"],
            "jira_acl_resolution_warning_count": 3,
        },
        error_message=None,
        started_at=now,
        finished_at=None,
        created_at=now,
    )
    latest_failure_job = Mock(
        status=SyncJobStatus.FAILED,
        finished_at=now,
        created_at=now,
        error_message="Rate limit exceeded twice.",
    )

    session.execute.side_effect = [
        ScalarOneOrNoneResult(None),
        ScalarOneOrNoneResult(latest_sync_job),
        ScalarOneOrNoneResult(latest_failure_job),
        ScalarOneOrNoneResult(None),
        ScalarOneOrNoneResult(latest_failure_job),
        AllResult(
            [
                Mock(status=SyncJobStatus.QUEUED, created_at=stale_backlog_time),
                Mock(status=SyncJobStatus.RUNNING, created_at=now),
            ]
        ),
        ScalarsResult([SyncJobStatus.FAILED, SyncJobStatus.FAILED, SyncJobStatus.SUCCEEDED]),
    ]

    serialized = service._serialize_connector(connector)

    assert serialized["health"]["queued_job_count"] == 1
    assert serialized["health"]["running_job_count"] == 1
    assert serialized["health"]["backlog_job_count"] == 1
    assert serialized["health"]["oldest_backlog_job_at"] == stale_backlog_time
    assert serialized["health"]["oldest_backlog_age_minutes"] is not None
    assert serialized["health"]["backlog_age_band"] == "stalled"
    assert serialized["health"]["consecutive_failure_count"] == 2
    assert serialized["health"]["latest_cursor_strategy"] == "change_token"
    assert serialized["health"]["latest_removed_document_count"] == 2
    assert serialized["health"]["latest_fail_closed_removed_document_count"] == 1
    assert serialized["health"]["latest_out_of_scope_count"] == 1
    assert serialized["health"]["latest_ambiguous_scope_count"] == 1
    assert serialized["health"]["latest_ambiguous_acl_count"] == 2
    assert serialized["health"]["latest_acl_hidden_count"] == 1
    assert serialized["health"]["plugin_health"]["jira"]["acl_capabilities"] == {
        "mode": "partial_fail_closed",
        "can_read_permission_schemes": True,
        "can_read_issue_security_schemes": False,
    }
    assert serialized["health"]["plugin_health"]["jira"]["acl_mode"] == "partial_fail_closed"
    assert serialized["health"]["plugin_health"]["jira"]["acl_unresolved_holder_count"] == 2
    assert serialized["health"]["plugin_health"]["jira"]["acl_unresolved_holder_types"] == [
        "projectLead",
        "userCustomField",
    ]
    assert serialized["health"]["plugin_health"]["jira"]["acl_resolution_warning_count"] == 3
    assert serialized["health"]["attention_reasons"] == [
        "missing_credentials",
        "connector_error",
        "repeated_failures",
        "stalled_backlog",
        "scope_gaps_detected",
        "acl_gaps_detected",
        "jira_acl_incomplete",
        "jira_acl_capability_incomplete",
        "fail_closed_acl_removals",
    ]
    assert serialized["health"]["last_failure_message"] == "Rate limit exceeded twice."
    assert serialized["health"]["is_healthy"] is False


def test_list_worker_drains_serializes_recent_worker_audit_events() -> None:
    session = Mock()
    service = ConnectorService(session=session)
    created_at = datetime.now(tz=UTC)
    event = Mock(
        id=uuid4(),
        event_name="worker.drain.completed",
        severity="warning",
        request_id="worker-drain:req-1",
        target_id="worker-drain:req-1",
        metadata_json={
            "max_runs": 2,
            "processed_runs": 2,
            "failed_runs": 1,
            "claimed_job_count": 2,
            "claimed_job_ids": ["job-1", "job-2"],
            "processed_connector_types": ["jira"],
            "duration_seconds": 1.75,
            "started_at": created_at.isoformat(),
            "completed_at": created_at.isoformat(),
            "requeued_stale_job_ids": ["job-stale-1"],
            "stale_running_job_timeout_minutes": 10,
        },
        created_at=created_at,
    )
    session.execute.return_value = ScalarsResult([event])

    drains = service.list_worker_drains(limit=5)

    assert len(drains) == 1
    assert drains[0]["event_name"] == "worker.drain.completed"
    assert drains[0]["severity"] == "warning"
    assert drains[0]["metadata_json"]["failed_runs"] == 1
    assert drains[0]["summary"]["claimed_job_count"] == 2
    assert drains[0]["summary"]["processed_connector_types"] == ["jira"]
    assert drains[0]["summary"]["duration_seconds"] == 1.75
    assert drains[0]["summary"]["started_at"] == created_at
    assert drains[0]["summary"]["requeued_stale_job_ids"] == ["job-stale-1"]
    assert drains[0]["summary"]["stale_running_job_timeout_minutes"] == 10
    session.execute.assert_called_once()


def test_serialize_connector_does_not_infer_fail_closed_removals_when_explicit_count_is_zero() -> None:
    session = Mock()
    service = ConnectorService(session=session)
    now = datetime.now(tz=UTC)
    connector = Mock(
        id=uuid4(),
        connector_type="google_drive",
        name="Docs Drive",
        status=ConnectorStatus.ACTIVE,
        config_json={},
        created_by_user_id=None,
        created_at=now,
        updated_at=now,
    )
    latest_sync_job = Mock(
        status=SyncJobStatus.SUCCEEDED,
        stats_json={
            "removed_document_count": 2,
            "fail_closed_removed_document_count": 0,
            "ambiguous_acl_count": 1,
            "acl_hidden_count": 1,
        },
        finished_at=now,
        created_at=now,
        error_message=None,
    )
    session.execute.side_effect = [
        ScalarOneOrNoneResult(None),
        ScalarOneOrNoneResult(latest_sync_job),
        ScalarOneOrNoneResult(None),
        ScalarOneOrNoneResult(latest_sync_job),
        ScalarOneOrNoneResult(latest_sync_job),
        AllResult([]),
        ScalarsResult([SyncJobStatus.SUCCEEDED]),
    ]

    serialized = service._serialize_connector(connector)

    assert serialized["health"]["latest_removed_document_count"] == 2
    assert serialized["health"]["latest_fail_closed_removed_document_count"] == 0
    assert serialized["health"]["attention_reasons"] == ["missing_credentials", "acl_gaps_detected"]


def test_get_operations_summary_aggregates_connector_health_and_drains(monkeypatch) -> None:
    session = Mock()
    service = ConnectorService(session=session)
    created_at = datetime.now(tz=UTC)

    connectors = [
        {
            "id": uuid4(),
            "connector_type": "jira",
            "plugin_id": "jira",
            "name": "Platform Jira",
            "status": ConnectorStatus.ERROR,
            "health": {
                "is_healthy": False,
                "backlog_job_count": 2,
                "running_job_count": 0,
                "consecutive_failure_count": 3,
                "backlog_age_band": "stalled",
                "oldest_backlog_age_minutes": 240,
                "latest_removed_document_count": 1,
                "latest_fail_closed_removed_document_count": 1,
                "latest_ambiguous_scope_count": 1,
                "latest_ambiguous_acl_count": 2,
                "latest_acl_hidden_count": 1,
                "plugin_health": {
                    "jira": {
                        "acl_mode": "partial_fail_closed",
                        "acl_unresolved_holder_count": 2,
                        "acl_capabilities": {"mode": "partial_fail_closed"},
                    }
                },
                "attention_reasons": [
                    "repeated_failures",
                    "stalled_backlog",
                    "scope_gaps_detected",
                    "acl_gaps_detected",
                    "jira_acl_incomplete",
                    "jira_acl_capability_incomplete",
                    "fail_closed_acl_removals",
                ],
            },
            "latest_sync_job": {"status": SyncJobStatus.FAILED},
        },
        {
            "id": uuid4(),
            "connector_type": "google_drive",
            "plugin_id": "google_drive",
            "name": "Docs Drive",
            "status": ConnectorStatus.ACTIVE,
            "health": {
                "is_healthy": True,
                "backlog_job_count": 0,
                "running_job_count": 1,
                "consecutive_failure_count": 0,
                "backlog_age_band": None,
                "oldest_backlog_age_minutes": None,
                "latest_removed_document_count": 0,
                "latest_fail_closed_removed_document_count": 0,
                "latest_ambiguous_scope_count": 0,
                "latest_ambiguous_acl_count": 0,
                "latest_acl_hidden_count": 0,
                "plugin_health": {},
                "attention_reasons": [],
            },
            "latest_sync_job": {"status": SyncJobStatus.RUNNING},
        },
    ]
    worker_drains = [
        {
            "event_name": "worker.drain.completed",
            "severity": "warning",
            "created_at": created_at,
        },
        {
            "event_name": "worker.drain.failed",
            "severity": "error",
            "created_at": created_at,
        },
    ]

    monkeypatch.setattr(ConnectorService, "list_connectors", lambda self: connectors)
    monkeypatch.setattr(ConnectorService, "list_worker_drains", lambda self, limit=10: worker_drains)

    summary = service.get_operations_summary()

    assert summary["total_connectors"] == 2
    assert summary["healthy_connectors"] == 1
    assert summary["unhealthy_connectors"] == 1
    assert summary["connectors_with_backlog"] == 1
    assert summary["connectors_with_running_jobs"] == 1
    assert summary["connectors_with_consecutive_failures"] == 1
    assert summary["stalled_connectors"] == 1
    assert summary["connectors_with_acl_gaps"] == 1
    assert summary["connectors_with_scope_gaps"] == 1
    assert summary["connectors_with_fail_closed_removals"] == 1
    assert summary["recent_warning_drains"] == 1
    assert summary["recent_failed_drains"] == 1
    assert summary["most_recent_drain_at"] == created_at
    assert summary["attention_connectors"][0]["name"] == "Platform Jira"
    assert summary["attention_connectors"][0]["plugin_id"] == "jira"
    assert summary["attention_connectors"][0]["attention_reasons"] == [
        "repeated_failures",
        "stalled_backlog",
        "scope_gaps_detected",
        "acl_gaps_detected",
        "jira_acl_incomplete",
        "jira_acl_capability_incomplete",
        "fail_closed_acl_removals",
    ]
    assert summary["attention_connectors"][0]["latest_removed_document_count"] == 1
    assert summary["attention_connectors"][0]["latest_ambiguous_scope_count"] == 1
    assert summary["attention_connectors"][0]["latest_ambiguous_acl_count"] == 2
    assert summary["attention_connectors"][0]["latest_acl_hidden_count"] == 1
    assert summary["attention_connectors"][0]["plugin_health"]["jira"]["acl_mode"] == "partial_fail_closed"
    assert summary["attention_connectors"][0]["plugin_health"]["jira"]["acl_unresolved_holder_count"] == 2


def test_trigger_worker_drain_posts_to_worker(monkeypatch) -> None:
    session = Mock()
    service = ConnectorService(session=session)
    actor = build_admin_actor()
    settings = type(
        "SettingsStub",
        (),
        {
            "worker_base_url": "https://worker.example.com",
            "worker_drain_shared_secret": "worker-secret",
            "worker_request_timeout_seconds": 12.0,
        },
    )()
    captured: dict[str, object] = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["headers"] = dict(request.header_items())
        captured["body"] = request.data.decode("utf-8")
        captured["timeout"] = timeout
        return FakeHttpResponse(
            {
                "processed_runs": 1,
                "succeeded_runs": 1,
                "failed_runs": 0,
                "total_document_count": 4,
                "total_chunk_count": 12,
                "idle_polls": 0,
                "last_job_status": "succeeded",
                "last_job_id": "job-1",
                "claimed_job_ids": ["job-1"],
                "processed_connector_types": ["jira"],
                "claimed_job_count": 1,
                "max_runs": 1,
                "max_runs_reached": True,
                "duration_seconds": 0.5,
                "started_at": "2026-03-20T10:00:00+00:00",
                "completed_at": "2026-03-20T10:00:00.500000+00:00",
                "requeued_stale_job_ids": ["job-stale-1"],
                "stale_running_job_timeout_minutes": 10,
            }
        )

    monkeypatch.setattr("app.connectors.service.get_settings", lambda: settings)
    monkeypatch.setattr(
        "app.connectors.service.ensure_actor_persisted",
        lambda db_session, current_actor: current_actor,
    )
    monkeypatch.setattr("app.connectors.service.urlopen", fake_urlopen)

    result = service.trigger_worker_drain(
        max_runs=1,
        requeue_stale_running_jobs=True,
        actor=actor,
        request_id="req-1",
    )

    assert result["processed_runs"] == 1
    assert result["claimed_job_count"] == 1
    assert result["requeued_stale_job_ids"] == ["job-stale-1"]
    assert result["stale_running_job_timeout_minutes"] == 10
    assert captured["url"] == "https://worker.example.com/internal/sync/drain"
    assert captured["timeout"] == 12.0
    assert json.loads(str(captured["body"])) == {
        "max_runs": 1,
        "requeue_stale_running_jobs": True,
        "request_id": "req-1",
    }
    assert captured["headers"]["X-request-id"] == "req-1"
    assert captured["headers"]["X-data-genie-worker-token"] == "worker-secret"
    session.commit.assert_called_once()


def test_trigger_worker_drain_requires_worker_configuration(monkeypatch) -> None:
    session = Mock()
    service = ConnectorService(session=session)
    settings = type(
        "SettingsStub",
        (),
        {
            "worker_base_url": None,
            "worker_drain_shared_secret": None,
            "worker_request_timeout_seconds": 12.0,
        },
    )()
    monkeypatch.setattr("app.connectors.service.get_settings", lambda: settings)

    try:
        service.trigger_worker_drain(
            max_runs=1,
            requeue_stale_running_jobs=False,
            actor=build_admin_actor(),
            request_id="req-1",
        )
    except Exception as exc:
        response = exc
    else:
        raise AssertionError("Expected worker drain request to fail without worker configuration.")

    assert response.status_code == 503


def test_trigger_worker_drain_surfaces_worker_failure_detail(monkeypatch) -> None:
    session = Mock()
    service = ConnectorService(session=session)
    settings = type(
        "SettingsStub",
        (),
        {
            "worker_base_url": "https://worker.example.com",
            "worker_drain_shared_secret": None,
            "worker_request_timeout_seconds": 12.0,
        },
    )()

    class ErrorBody:
        def read(self):
            return b'{"detail":"Worker drain token is required for this endpoint."}'

        def close(self):
            return None

    def fake_urlopen(_request, timeout):
        raise HTTPError(
            url="https://worker.example.com/internal/sync/drain",
            code=401,
            msg="Unauthorized",
            hdrs=None,
            fp=ErrorBody(),
        )

    monkeypatch.setattr("app.connectors.service.get_settings", lambda: settings)
    monkeypatch.setattr(
        "app.connectors.service.ensure_actor_persisted",
        lambda db_session, current_actor: current_actor,
    )
    monkeypatch.setattr("app.connectors.service.urlopen", fake_urlopen)

    try:
        service.trigger_worker_drain(
            max_runs=1,
            requeue_stale_running_jobs=False,
            actor=build_admin_actor(),
            request_id="req-1",
        )
    except Exception as exc:
        response = exc
    else:
        raise AssertionError("Expected worker drain request to fail.")

    assert response.status_code == 502
    assert "Worker drain token is required" in response.detail


def test_trigger_worker_drain_logs_connection_failure(monkeypatch, caplog) -> None:
    session = Mock()
    service = ConnectorService(session=session)
    settings = type(
        "SettingsStub",
        (),
        {
            "worker_base_url": "http://localhost:8080",
            "worker_drain_shared_secret": None,
            "worker_request_timeout_seconds": 12.0,
        },
    )()

    def fake_urlopen(_request, timeout):
        raise URLError("[Errno 111] Connection refused")

    monkeypatch.setattr("app.connectors.service.get_settings", lambda: settings)
    monkeypatch.setattr(
        "app.connectors.service.ensure_actor_persisted",
        lambda db_session, current_actor: current_actor,
    )
    monkeypatch.setattr("app.connectors.service.urlopen", fake_urlopen)

    with caplog.at_level("WARNING", logger="data_genie.connectors"):
        with pytest.raises(HTTPException) as exc_info:
            service.trigger_worker_drain(
                max_runs=1,
                requeue_stale_running_jobs=False,
                actor=build_admin_actor(),
                request_id="req-1",
            )

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail == "Worker drain request could not reach the worker service."
    assert "worker_drain_request_unreachable" in caplog.text
    assert "http://localhost:8080/internal/sync/drain" in caplog.text


def test_connector_routes_require_admin() -> None:
    client = TestClient(app)

    response = client.get(
        "/api/connectors",
        headers={"X-Data-Genie-User": "member@example.com", "X-Data-Genie-Admin": "false"},
    )

    assert response.status_code == 403


def test_connector_admin_routes_use_service_dependency(monkeypatch) -> None:
    fake_service = FakeConnectorService()
    session = Mock()
    app.dependency_overrides[get_db_session] = lambda: session
    monkeypatch.setattr("app.auth.service.ensure_actor_persisted", lambda db_session, actor: actor)
    app.dependency_overrides[connector_service_dependency] = lambda: fake_service
    client = TestClient(app)

    try:
        catalog_response = client.get("/api/connectors/plugins", headers=admin_headers())
        list_response = client.get("/api/connectors", headers=admin_headers())
        create_response = client.post(
            "/api/connectors",
            headers=admin_headers(),
            json={
                "plugin_id": "jira",
                "name": "Platform Jira",
                "config_json": {"project_keys": ["PLAT"]},
                "credential": {
                    "auth_kind": "oauth",
                    "env_ref": "projects/test/secrets/jira-oauth",
                },
            },
        )
        detail_response = client.get(f"/api/connectors/{fake_service.connector_id}", headers=admin_headers())
        update_response = client.patch(
            f"/api/connectors/{fake_service.connector_id}",
            headers=admin_headers(),
            json={
                "name": "Platform Jira Cloud",
                "config_json": {"project_keys": ["PLAT", "OPS"]},
                "credential": {
                    "auth_kind": "oauth",
                    "env_ref": "projects/test/secrets/jira-oauth-v2",
                },
            },
        )
        jobs_response = client.get(f"/api/connectors/{fake_service.connector_id}/jobs", headers=admin_headers())
        worker_drains_response = client.get("/api/connectors/worker-drains", headers=admin_headers())
        operations_summary_response = client.get("/api/connectors/operations/summary", headers=admin_headers())
        sync_response = client.post(
            f"/api/connectors/{fake_service.connector_id}/sync",
            headers=admin_headers(),
            json={"cursor_token": None},
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        app.dependency_overrides.pop(connector_service_dependency, None)

    assert catalog_response.status_code == 200
    assert catalog_response.json()[0]["connector_type"] == "jira"

    assert list_response.status_code == 200
    assert list_response.json()[0]["has_credentials"] is True
    assert list_response.json()[0]["health"]["is_healthy"] is False
    assert list_response.json()[0]["health"]["sync_state_source_cursor"]["kind"] == "jira.issue_search_cursor"
    assert list_response.json()[0]["health"]["backlog_job_count"] == 1
    assert list_response.json()[0]["health"]["backlog_age_band"] == "aging"
    assert list_response.json()[0]["health"]["attention_reasons"] == ["aging_backlog"]
    assert list_response.json()[0]["latest_sync_job"]["status"] == "succeeded"

    assert create_response.status_code == 201
    assert create_response.json()["name"] == "Platform Jira"

    assert detail_response.status_code == 200
    assert detail_response.json()["id"] == str(fake_service.connector_id)

    assert update_response.status_code == 200
    assert update_response.json()["credential"]["env_ref"] is None
    assert update_response.json()["credential"]["has_value"] is True

    assert jobs_response.status_code == 200
    assert jobs_response.json()[0]["status"] == "queued"

    assert worker_drains_response.status_code == 200
    assert worker_drains_response.json()[0]["event_name"] == "worker.drain.completed"
    assert worker_drains_response.json()[0]["metadata_json"]["failed_runs"] == 1
    assert worker_drains_response.json()[0]["summary"]["claimed_job_count"] == 2
    assert worker_drains_response.json()[0]["summary"]["max_runs_reached"] is True

    assert operations_summary_response.status_code == 200
    assert operations_summary_response.json()["total_connectors"] == 1
    assert operations_summary_response.json()["recent_warning_drains"] == 1
    assert operations_summary_response.json()["attention_connectors"][0]["backlog_age_band"] == "aging"

    assert sync_response.status_code == 202
    assert sync_response.json()["id"] == str(fake_service.job_id)
    assert sync_response.json()["stats_json"]["full_sync"] is False
    assert fake_service.last_enqueue_sync_kwargs is not None
    assert fake_service.last_enqueue_sync_kwargs["connector_id"] == fake_service.connector_id
    assert fake_service.last_enqueue_sync_kwargs["cursor_token"] is None
    assert fake_service.last_enqueue_sync_kwargs["full_sync"] is False
    assert fake_service.last_enqueue_sync_kwargs["request_id"]


def test_connector_sync_route_supports_full_sync_flag() -> None:
    fake_service = FakeConnectorService()
    session = Mock()
    app.dependency_overrides[get_db_session] = lambda: session
    app.dependency_overrides[connector_service_dependency] = lambda: fake_service
    app.dependency_overrides[require_persisted_admin_actor] = build_admin_actor

    try:
        client = TestClient(app)
        response = client.post(
            f"/api/connectors/{fake_service.connector_id}/sync",
            headers=admin_headers(),
            json={"cursor_token": None, "full_sync": True},
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        app.dependency_overrides.pop(connector_service_dependency, None)
        app.dependency_overrides.pop(require_persisted_admin_actor, None)

    assert response.status_code == 202
    assert response.json()["stats_json"]["full_sync"] is True
    assert fake_service.last_enqueue_sync_kwargs is not None
    assert fake_service.last_enqueue_sync_kwargs["full_sync"] is True


def test_add_google_drive_folder_route_uses_service_dependency() -> None:
    fake_service = FakeConnectorService()
    session = Mock()
    app.dependency_overrides[get_db_session] = lambda: session
    app.dependency_overrides[connector_service_dependency] = lambda: fake_service
    app.dependency_overrides[require_persisted_admin_actor] = build_admin_actor

    try:
        client = TestClient(app)
        response = client.post(
            f"/api/connectors/{fake_service.connector_id}/plugins/google_drive/actions/add-folder",
            headers=admin_headers(),
            json={"payload": {"folder_id": "folder-123"}},
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        app.dependency_overrides.pop(connector_service_dependency, None)
        app.dependency_overrides.pop(require_persisted_admin_actor, None)

    assert response.status_code == 200
    assert response.json()["connector"]["config_json"]["folder_ids"] == ["folder-123"]
    assert fake_service.last_add_google_drive_folder_kwargs is not None
    assert fake_service.last_add_google_drive_folder_kwargs["folder_id"] == "folder-123"


def test_list_google_drive_folders_route_uses_service_dependency() -> None:
    fake_service = FakeConnectorService()
    session = Mock()
    app.dependency_overrides[get_db_session] = lambda: session
    app.dependency_overrides[connector_service_dependency] = lambda: fake_service
    app.dependency_overrides[require_persisted_admin_actor] = build_admin_actor

    try:
        client = TestClient(app)
        response = client.get(
            f"/api/connectors/{fake_service.connector_id}/plugins/google_drive/resources/folders",
            headers=admin_headers(),
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        app.dependency_overrides.pop(connector_service_dependency, None)
        app.dependency_overrides.pop(require_persisted_admin_actor, None)

    assert response.status_code == 200
    assert response.json() == [
        {
            "folder_id": "folder-123",
            "name": "Product Docs",
            "web_view_link": "https://drive.google.com/drive/folders/folder-123",
            "drive_id": "drive-001",
        }
    ]


def test_google_drive_folder_sync_route_uses_service_dependency() -> None:
    fake_service = FakeConnectorService()
    session = Mock()
    app.dependency_overrides[get_db_session] = lambda: session
    app.dependency_overrides[connector_service_dependency] = lambda: fake_service
    app.dependency_overrides[require_persisted_admin_actor] = build_admin_actor

    try:
        client = TestClient(app)
        response = client.post(
            f"/api/connectors/{fake_service.connector_id}/plugins/google_drive/actions/sync-folder",
            headers=admin_headers(),
            json={"payload": {"folder_id": "folder-123"}},
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        app.dependency_overrides.pop(connector_service_dependency, None)
        app.dependency_overrides.pop(require_persisted_admin_actor, None)

    assert response.status_code == 200
    assert fake_service.last_enqueue_google_drive_folder_sync_kwargs is not None
    assert fake_service.last_enqueue_google_drive_folder_sync_kwargs["folder_id"] == "folder-123"


def test_remove_google_drive_folder_route_uses_service_dependency() -> None:
    fake_service = FakeConnectorService()
    session = Mock()
    app.dependency_overrides[get_db_session] = lambda: session
    app.dependency_overrides[connector_service_dependency] = lambda: fake_service
    app.dependency_overrides[require_persisted_admin_actor] = build_admin_actor

    try:
        client = TestClient(app)
        response = client.post(
            f"/api/connectors/{fake_service.connector_id}/plugins/google_drive/actions/remove-folder",
            headers=admin_headers(),
            json={"payload": {"folder_id": "folder-123"}},
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        app.dependency_overrides.pop(connector_service_dependency, None)
        app.dependency_overrides.pop(require_persisted_admin_actor, None)

    assert response.status_code == 200
    assert response.json()["sync_job"]["stats_json"]["full_sync"] is True
    assert fake_service.last_remove_google_drive_folder_kwargs is not None
    assert fake_service.last_remove_google_drive_folder_kwargs["folder_id"] == "folder-123"


def test_connector_list_route_uses_real_service_boundary(monkeypatch) -> None:
    connector_id = uuid4()
    now = datetime.now(tz=UTC)
    stale_backlog_time = now - timedelta(hours=3)
    connector = type(
        "ConnectorStub",
        (),
        {
            "id": connector_id,
            "connector_type": "google_drive",
            "name": "Docs Drive",
            "status": ConnectorStatus.ERROR,
            "config_json": {
                "drive_id": "drive-001",
                "sync_state": {
                    "cursor_token": "change-token-2",
                    "source_cursor": {
                        "kind": "google_drive.change_token",
                        "start_page_token": "change-token-2",
                        "drive_id": "drive-001",
                        "folder_ids": ["folder-123"],
                    },
                },
            },
            "created_by_user_id": None,
            "created_at": now,
            "updated_at": now,
        },
    )()
    latest_sync_job = type(
        "SyncJobStub",
        (),
        {
            "id": uuid4(),
            "connector_id": connector_id,
            "status": SyncJobStatus.FAILED,
            "triggered_by_user_id": None,
            "cursor_token": "change-token-2",
            "stats_json": {"ambiguous_acl_count": 1, "acl_hidden_count": 1},
            "error_message": "ACL evidence was ambiguous.",
            "started_at": now,
            "finished_at": now,
            "created_at": now,
        },
    )()
    backlog_job = type(
        "BacklogJobStub",
        (),
        {"status": SyncJobStatus.QUEUED, "created_at": stale_backlog_time},
    )()
    session = Mock()
    session.execute.side_effect = [
        ScalarsResult([connector]),
        ScalarOneOrNoneResult(None),
        ScalarOneOrNoneResult(latest_sync_job),
        ScalarOneOrNoneResult(latest_sync_job),
        ScalarOneOrNoneResult(None),
        ScalarOneOrNoneResult(latest_sync_job),
        AllResult([backlog_job]),
        ScalarsResult([SyncJobStatus.FAILED]),
    ]
    app.dependency_overrides[get_db_session] = lambda: session
    monkeypatch.setattr("app.auth.service.ensure_actor_persisted", lambda db_session, actor: actor)
    client = TestClient(app)

    try:
        response = client.get("/api/connectors", headers=admin_headers())
    finally:
        app.dependency_overrides.pop(get_db_session, None)

    assert response.status_code == 200
    payload = response.json()
    assert payload[0]["connector_type"] == "google_drive"
    assert payload[0]["health"]["sync_state_source_cursor"]["kind"] == "google_drive.change_token"
    assert payload[0]["health"]["backlog_age_band"] == "stalled"
    assert payload[0]["health"]["latest_ambiguous_acl_count"] == 1
    assert payload[0]["health"]["latest_acl_hidden_count"] == 1
    assert payload[0]["health"]["attention_reasons"] == [
        "missing_credentials",
        "connector_error",
        "stalled_backlog",
        "queued_without_worker",
        "latest_run_failed",
        "acl_gaps_detected",
    ]


def test_connector_operations_summary_route_uses_real_service_boundary(monkeypatch) -> None:
    connector_id = uuid4()
    now = datetime.now(tz=UTC)
    stale_backlog_time = now - timedelta(hours=3)
    connector = type(
        "ConnectorStub",
        (),
        {
            "id": connector_id,
            "connector_type": "google_drive",
            "name": "Docs Drive",
            "status": ConnectorStatus.ERROR,
            "config_json": {"drive_id": "drive-001", "sync_state": {"cursor_token": "change-token-2"}},
            "created_by_user_id": None,
            "created_at": now,
            "updated_at": now,
        },
    )()
    latest_sync_job = type(
        "SyncJobStub",
        (),
        {
            "id": uuid4(),
            "connector_id": connector_id,
            "status": SyncJobStatus.FAILED,
            "triggered_by_user_id": None,
            "cursor_token": "change-token-2",
            "stats_json": {
                "removed_document_count": 1,
                "ambiguous_scope_count": 1,
                "ambiguous_acl_count": 1,
                "acl_hidden_count": 1,
            },
            "error_message": "ACL evidence was ambiguous.",
            "started_at": now,
            "finished_at": now,
            "created_at": now,
        },
    )()
    backlog_job = type(
        "BacklogJobStub",
        (),
        {"status": SyncJobStatus.QUEUED, "created_at": stale_backlog_time},
    )()
    session = Mock()
    session.execute.side_effect = [
        ScalarsResult([connector]),
        ScalarOneOrNoneResult(None),
        ScalarOneOrNoneResult(latest_sync_job),
        ScalarOneOrNoneResult(latest_sync_job),
        ScalarOneOrNoneResult(None),
        ScalarOneOrNoneResult(latest_sync_job),
        AllResult([backlog_job]),
        ScalarsResult([SyncJobStatus.FAILED]),
    ]
    app.dependency_overrides[get_db_session] = lambda: session
    monkeypatch.setattr("app.auth.service.ensure_actor_persisted", lambda db_session, actor: actor)
    monkeypatch.setattr(
        ConnectorService,
        "list_worker_drains",
        lambda self, limit=10: [
            {
                "event_name": "worker.drain.completed",
                "severity": "warning",
                "created_at": now,
            }
        ],
    )
    client = TestClient(app)

    try:
        response = client.get("/api/connectors/operations/summary", headers=admin_headers())
    finally:
        app.dependency_overrides.pop(get_db_session, None)

    assert response.status_code == 200
    payload = response.json()
    assert payload["total_connectors"] == 1
    assert payload["unhealthy_connectors"] == 1
    assert payload["connectors_with_backlog"] == 1
    assert payload["connectors_with_acl_gaps"] == 1
    assert payload["connectors_with_scope_gaps"] == 1
    assert payload["connectors_with_fail_closed_removals"] == 1
    assert payload["recent_warning_drains"] == 1
    assert payload["attention_connectors"][0]["connector_id"] == str(connector_id)
    assert payload["attention_connectors"][0]["plugin_id"] == "google_drive"
    assert payload["attention_connectors"][0]["latest_sync_job_status"] == "failed"
    assert payload["attention_connectors"][0]["latest_removed_document_count"] == 1


def test_connector_worker_drains_route_uses_real_service_boundary(monkeypatch) -> None:
    created_at = datetime.now(tz=UTC)
    event = Mock(
        id=uuid4(),
        event_name="worker.drain.completed",
        severity="warning",
        request_id="worker-drain:req-1",
        target_id="worker-drain:req-1",
        metadata_json={
            "max_runs": 2,
            "processed_runs": 2,
            "failed_runs": 1,
            "claimed_job_count": 2,
            "claimed_job_ids": ["job-1", "job-2"],
            "processed_connector_types": ["jira"],
            "duration_seconds": 1.75,
            "started_at": created_at.isoformat(),
            "completed_at": created_at.isoformat(),
        },
        created_at=created_at,
    )
    session = Mock()
    session.execute.return_value = ScalarsResult([event])
    app.dependency_overrides[get_db_session] = lambda: session
    monkeypatch.setattr("app.auth.service.ensure_actor_persisted", lambda db_session, actor: actor)
    client = TestClient(app)

    try:
        response = client.get("/api/connectors/worker-drains", headers=admin_headers())
    finally:
        app.dependency_overrides.pop(get_db_session, None)

    assert response.status_code == 200
    payload = response.json()
    assert payload[0]["event_name"] == "worker.drain.completed"
    assert payload[0]["summary"]["claimed_job_count"] == 2
    assert payload[0]["summary"]["duration_seconds"] == 1.75


def test_jira_oauth_authorization_url_includes_expected_state_and_scope() -> None:
    settings = Settings(
        jira_oauth_client_id="jira-client",
        jira_oauth_client_secret="jira-secret",
        jira_oauth_state_secret="state-secret",
    )

    authorization_url, state = build_jira_oauth_authorization_url(
        settings=settings,
        connector_id="connector-123",
        redirect_uri="https://app.example.com/auth/callback",
    )

    parsed_url = urlparse(authorization_url)
    query = parse_qs(parsed_url.query)

    assert parsed_url.scheme == "https"
    assert parsed_url.netloc == "auth.atlassian.com"
    assert query["client_id"] == ["jira-client"]
    assert query["redirect_uri"] == ["https://app.example.com/auth/callback"]
    assert query["response_type"] == ["code"]
    assert query["prompt"] == ["consent"]
    assert query["scope"] == [
        "read:jira-work read:jira-user write:jira-work manage:jira-configuration offline_access"
    ]
    assert query["state"] == [state]


def test_verify_jira_oauth_state_accepts_matching_signed_payload() -> None:
    settings = Settings(
        jira_oauth_client_id="jira-client",
        jira_oauth_client_secret="jira-secret",
        jira_oauth_state_secret="state-secret",
    )

    _, state = build_jira_oauth_authorization_url(
        settings=settings,
        connector_id="connector-123",
        redirect_uri="https://app.example.com/auth/callback",
    )

    verify_jira_oauth_state(
        settings=settings,
        state=state,
        connector_id="connector-123",
        redirect_uri="https://app.example.com/auth/callback",
    )


def test_verify_jira_oauth_state_rejects_tampered_payload() -> None:
    settings = Settings(
        jira_oauth_client_id="jira-client",
        jira_oauth_client_secret="jira-secret",
        jira_oauth_state_secret="state-secret",
    )

    _, state = build_jira_oauth_authorization_url(
        settings=settings,
        connector_id="connector-123",
        redirect_uri="https://app.example.com/auth/callback",
    )
    tampered_state = state.replace("connector-123", "connector-456") if "connector-123" in state else f"{state}x"

    with pytest.raises(HTTPException) as exc_info:
        verify_jira_oauth_state(
            settings=settings,
            state=tampered_state,
            connector_id="connector-123",
            redirect_uri="https://app.example.com/auth/callback",
        )

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "Jira OAuth callback state could not be verified."


def test_connector_service_completes_connector_plugin_auth_for_jira(monkeypatch) -> None:
    connector_id = uuid4()
    connector = SimpleNamespace(
        id=connector_id,
        connector_type="jira",
        name="Platform Jira",
        config_json={"base_url": "https://jira.example.com"},
    )
    session = Mock()
    session.add = Mock()
    session.commit = Mock()
    session.refresh = Mock()

    service = ConnectorService(session=session)
    actor = SimpleNamespace(email="alex@example.com")
    token_bundle = JiraOAuthTokenBundle(
        refresh_token="refresh-token-123",
        access_token="access-token-123",
        access_token_expires_at=datetime.now(tz=UTC) + timedelta(minutes=30),
    )

    monkeypatch.setattr(ConnectorService, "_get_connector_model", lambda self, _connector_id: connector)
    monkeypatch.setattr(ConnectorService, "_get_connector_credential_model", lambda self, _connector_id: None)
    monkeypatch.setattr(ConnectorService, "_serialize_connector", lambda self, _connector: {"id": str(connector_id)})
    monkeypatch.setattr("data_genie_plugin_jira.api.service.ensure_actor_persisted", lambda _session, current_actor: current_actor)
    monkeypatch.setattr("data_genie_plugin_jira.api.service.get_settings", lambda: Settings(jira_oauth_state_secret="state-secret"))
    monkeypatch.setattr("data_genie_plugin_jira.api.service.verify_jira_oauth_state", lambda **_: None)
    monkeypatch.setattr("data_genie_plugin_jira.api.service.exchange_jira_authorization_code", lambda **_: token_bundle)
    monkeypatch.setattr(
        "data_genie_plugin_jira.api.service.probe_jira_acl_capabilities",
        lambda **kwargs: {"mode": "full", "can_map_actor_identities": True},
    )

    result = service.complete_connector_plugin_auth(
        connector_id=connector_id,
        plugin_id="jira",
        code="authorization-code-123",
        state="verified-state",
        redirect_uri="https://app.example.com/auth/callback",
        actor=actor,
        request_id="req-1",
    )

    credential = session.add.call_args_list[0].args[0]
    assert isinstance(credential, ConnectorCredential)
    assert credential.auth_kind == "oauth_refresh_token"
    assert credential.env_ref is None
    assert credential.value == "refresh-token-123"
    assert credential.access_token == "access-token-123"
    assert credential.access_token_expires_at == token_bundle.access_token_expires_at
    assert connector.config_json["jira_acl_capabilities"] == {
        "mode": "full",
        "can_map_actor_identities": True,
    }


def test_refresh_jira_connector_credential_reuses_cached_access_token(monkeypatch) -> None:
    credential = ConnectorCredential(
        id=uuid4(),
        connector_id=uuid4(),
        auth_kind="oauth_refresh_token",
        env_ref=None,
        value="refresh-token-123",
        access_token="cached-access-token",
        access_token_expires_at=datetime.now(tz=UTC) + timedelta(minutes=10),
        rotated_at=None,
    )
    session = Mock()

    def fail_refresh(**_: object) -> None:
        raise AssertionError("refresh_jira_access_token should not be called for a fresh cached access token")

    monkeypatch.setattr("data_genie_plugin_jira.api.oauth_credentials.refresh_jira_access_token", fail_refresh)

    token_bundle = refresh_jira_connector_credential(session=session, credential=credential)

    assert token_bundle.access_token == "cached-access-token"
    assert token_bundle.refresh_token == "refresh-token-123"
    assert token_bundle.access_token_expires_at == credential.access_token_expires_at


def test_connector_service_completes_user_plugin_auth_for_jira(monkeypatch) -> None:
    connector_id = uuid4()
    user_id = uuid4()
    connector = SimpleNamespace(
        id=connector_id,
        connector_type="jira",
        name="Platform Jira",
        config_json={"base_url": "https://jira.example.com"},
    )
    session = Mock()
    session.add = Mock()
    session.commit = Mock()
    session.flush = Mock()

    service = ConnectorService(session=session)
    actor = SimpleNamespace(email="alex@example.com", user_id=user_id)
    token_bundle = JiraOAuthTokenBundle(
        refresh_token="refresh-token-123",
        access_token="access-token-123",
        access_token_expires_at=datetime.now(tz=UTC) + timedelta(minutes=30),
    )

    monkeypatch.setattr(ConnectorService, "_get_connector_model", lambda self, _connector_id: connector)
    monkeypatch.setattr(ConnectorService, "_get_user_oauth_credential_model_by_provider", lambda self, **kwargs: None)
    monkeypatch.setattr("data_genie_plugin_jira.api.service.is_workspace_jira_connector_ready", lambda **kwargs: True)
    monkeypatch.setattr("data_genie_plugin_jira.api.service.serialize_user_plugin_connection", lambda **kwargs: {"connector_id": str(connector_id)})
    monkeypatch.setattr("data_genie_plugin_jira.api.service.get_jira_current_user", lambda **kwargs: {
        "accountId": "jira-account-123",
        "displayName": "Alex Example",
        "emailAddress": "alex@example.com",
    })
    monkeypatch.setattr("data_genie_plugin_jira.api.service.upsert_jira_actor_identity_from_user_profile", lambda **kwargs: None)
    monkeypatch.setattr("data_genie_plugin_jira.api.service.ensure_actor_persisted", lambda _session, current_actor: current_actor)
    monkeypatch.setattr("data_genie_plugin_jira.api.service.get_settings", lambda: Settings(jira_oauth_state_secret="state-secret"))
    monkeypatch.setattr("data_genie_plugin_jira.api.service.verify_jira_oauth_state", lambda **_: None)
    monkeypatch.setattr("data_genie_plugin_jira.api.service.exchange_jira_authorization_code", lambda **_: token_bundle)
    monkeypatch.setattr(
        "data_genie_plugin_jira.api.service.resolve_jira_oauth_resource",
        lambda **_: SimpleNamespace(url="https://jira.example.com", cloud_id="cloud-123"),
    )

    result = service.complete_user_plugin_auth(
        plugin_id="jira",
        connector_id=connector_id,
        code="authorization-code-123",
        state="verified-state",
        redirect_uri="https://app.example.com/auth/callback",
        actor=actor,
        request_id="req-1",
    )

    credential = session.add.call_args_list[0].args[0]
    assert isinstance(credential, ConnectorUserOAuthCredential)
    assert credential.refresh_token == "refresh-token-123"
    assert credential.access_token == "access-token-123"
    assert credential.access_token_expires_at == token_bundle.access_token_expires_at
    assert result == {"connector_id": str(connector_id)}


def test_refresh_jira_user_oauth_credential_reuses_cached_access_token(monkeypatch) -> None:
    credential = ConnectorUserOAuthCredential(
        id=uuid4(),
        connector_id=uuid4(),
        user_id=uuid4(),
        provider="jira",
        refresh_token="refresh-token-123",
        access_token="cached-access-token",
        access_token_expires_at=datetime.now(tz=UTC) + timedelta(minutes=10),
        status="connected",
        last_verified_at=datetime.now(tz=UTC),
        revoked_at=None,
    )
    session = Mock()

    def fail_refresh(**_: object) -> None:
        raise AssertionError("refresh_jira_access_token should not be called for a fresh cached access token")

    monkeypatch.setattr("data_genie_plugin_jira.api.user_oauth_credentials.refresh_jira_access_token", fail_refresh)

    token_bundle = refresh_jira_user_oauth_credential(session=session, credential=credential)

    assert token_bundle.access_token == "cached-access-token"
    assert token_bundle.refresh_token == "refresh-token-123"
    assert token_bundle.access_token_expires_at == credential.access_token_expires_at


def test_resolve_jira_access_token_and_api_base_url_supports_env_backed_base_url(monkeypatch) -> None:
    monkeypatch.setenv("DATA_GENIE_TEST_JIRA_BASE_URL", "https://jira.example.com")

    service = SimpleNamespace(session=Mock())
    connector = SimpleNamespace(config_json={"base_url": "env:DATA_GENIE_TEST_JIRA_BASE_URL"})
    credential = SimpleNamespace(auth_kind="oauth", env_ref=None, value="access-token-123")

    access_token, api_base_url = resolve_jira_access_token_and_api_base_url(
        service=service,
        connector=connector,
        credential=credential,
    )

    assert access_token == "access-token-123"
    assert api_base_url == "https://jira.example.com"


def test_probe_jira_acl_capabilities_supports_env_backed_project_keys(monkeypatch) -> None:
    monkeypatch.setenv("DATA_GENIE_TEST_JIRA_PROJECT_KEYS", "PLAT,OPS")

    service = SimpleNamespace(session=Mock())
    connector = SimpleNamespace(
        connector_type="jira",
        config_json={"project_keys": "env:DATA_GENIE_TEST_JIRA_PROJECT_KEYS"},
    )
    credential = SimpleNamespace()
    requested_paths: list[str | None] = []

    monkeypatch.setattr(
        "data_genie_plugin_jira.api.capabilities.resolve_jira_access_token_and_api_base_url",
        lambda service, *, connector, credential: ("access-token-123", "https://jira.example.com"),
    )

    def fake_probe_get(*, api_base_url, access_token, path, accept_404=False, timeout_seconds=None, urlopen_fn=None):
        requested_paths.append(path)
        return True

    monkeypatch.setattr("data_genie_plugin_jira.api.capabilities.jira_probe_get", fake_probe_get)

    result = probe_jira_acl_capabilities(service=service, connector=connector, credential=credential)

    assert result["mode"] == "full"
    assert requested_paths[0] == "/rest/api/3/project/PLAT/permissionscheme"
