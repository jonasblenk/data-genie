from __future__ import annotations

from datetime import UTC, datetime
from typing import cast
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.admin_users.service import AdminUserService
from app.api.routes.admin_users import admin_user_service_dependency
from app.auth.service import CurrentActor
from app.db.models import IdentityProvider
from app.main import app


class FakeAdminUserService:
    def __init__(self) -> None:
        self.user_id = uuid4()
        self.created_at = datetime.now(tz=UTC)
        self.created: list[dict[str, object]] = []
        self.updated: list[dict[str, object]] = []
        self.deleted: list[dict[str, object]] = []

    def list_users(self) -> list[dict[str, object]]:
        return [
            {
                "id": self.user_id,
                "email": "alex@example.com",
                "display_name": "Alex Example",
                "profile_image_url": "https://example.com/alex.png",
                "identity_provider": IdentityProvider.DEVELOPMENT,
                "external_subject": "alex@example.com",
                "is_active": True,
                "is_admin": True,
                "is_auditor": False,
                "role": "admin",
                "last_login_at": self.created_at,
                "created_at": self.created_at,
                "updated_at": self.created_at,
            }
        ]

    def create_user(self, **kwargs: object) -> dict[str, object]:
        self.created.append(kwargs)
        return self.list_users()[0]

    def update_user_role(self, **kwargs: object) -> dict[str, object]:
        self.updated.append(kwargs)
        return {
            **self.list_users()[0],
            "is_admin": False,
            "role": "member",
        }

    def delete_user(self, **kwargs: object) -> None:
        self.deleted.append(kwargs)


def admin_headers() -> dict[str, str]:
    return {
        "X-Data-Genie-User": "admin@example.com",
        "X-Data-Genie-Name": "Admin Example",
        "X-Data-Genie-Admin": "true",
        "X-Data-Genie-Principals": "admin@example.com,group:platform-admins",
    }


def build_actor() -> CurrentActor:
    return CurrentActor(
        email="admin@example.com",
        display_name="Admin Example",
        identity_provider="development",
        is_admin=True,
        is_auditor=False,
        principal_ids=["user:admin@example.com", "group:platform-admins"],
    )


@pytest.mark.parametrize(
    ("method", "path_builder", "json_body", "expected_status", "assert_response"),
    [
        (
            "get",
            lambda service: "/api/admin/users",
            None,
            200,
            lambda response, service: (
                response.json()[0]["email"] == "alex@example.com"
                and response.json()[0]["role"] == "admin"
            ),
        ),
        (
            "post",
            lambda service: "/api/admin/users",
            {"email": "alex@example.com", "display_name": "Alex Example", "role": "admin"},
            201,
            lambda response, service: (
                service.created[0]["email"] == "alex@example.com" and service.created[0]["role"] == "admin"
            ),
        ),
        (
            "patch",
            lambda service: f"/api/admin/users/{service.user_id}",
            {"role": "member"},
            200,
            lambda response, service: (
                service.updated[0]["role"] == "member" and response.json()["role"] == "member"
            ),
        ),
        (
            "delete",
            lambda service: f"/api/admin/users/{service.user_id}",
            None,
            204,
            lambda response, service: service.deleted[0]["user_id"] == service.user_id,
        ),
    ],
)
def test_admin_user_routes_use_service_dependency(
    method: str,
    path_builder,
    json_body: dict[str, str] | None,
    expected_status: int,
    assert_response,
) -> None:
    fake_service = FakeAdminUserService()
    app.dependency_overrides[admin_user_service_dependency] = lambda: fake_service
    client = TestClient(app)

    try:
        response = client.request(
            method=method,
            url=path_builder(fake_service),
            headers=admin_headers(),
            json=json_body,
        )
    finally:
        app.dependency_overrides.pop(admin_user_service_dependency, None)

    assert response.status_code == expected_status
    assert assert_response(response, fake_service)


def test_admin_user_service_rejects_deleting_last_admin(monkeypatch: pytest.MonkeyPatch) -> None:
    service = AdminUserService(session=Mock())
    user_id = uuid4()
    user = type("User", (), {"is_admin": True, "id": user_id, "email": "admin@example.com"})()
    monkeypatch.setattr(AdminUserService, "_get_user_model", lambda _self, _user_id: user)
    monkeypatch.setattr(AdminUserService, "_count_admin_users", lambda _self: 1)

    with pytest.raises(HTTPException) as exc_info:
        service.delete_user(
            user_id=user_id,
            actor=build_actor(),
            request_id="req-1",
        )

    assert exc_info.value.status_code == 400
    assert "last admin" in exc_info.value.detail


def test_admin_user_service_rejects_demoting_last_admin(monkeypatch: pytest.MonkeyPatch) -> None:
    service = AdminUserService(session=Mock())
    user_id = uuid4()
    user = type("User", (), {"is_admin": True, "id": user_id})()
    monkeypatch.setattr(AdminUserService, "_get_user_model", lambda _self, _user_id: user)
    monkeypatch.setattr(AdminUserService, "_count_admin_users", lambda _self: 1)

    with pytest.raises(HTTPException) as exc_info:
        service.update_user_role(
            user_id=user_id,
            role="member",
            actor=build_actor(),
            request_id="req-1",
        )

    assert exc_info.value.status_code == 400
    assert "last admin" in exc_info.value.detail
