from __future__ import annotations

from datetime import UTC, datetime
from typing import cast
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.admin_settings.provider_model_discovery import discover_provider_models
from app.admin_settings.service import AdminSettingsService
from app.api.routes.admin_settings import admin_settings_service_dependency
from app.auth.service import CurrentActor
from app.chat.providers import ResolvedChatConfiguration
from app.config import Settings
from app.db.session import get_db_session
from app.main import app


class FakeAdminSettingsService:
    def __init__(self) -> None:
        self.updated: list[dict[str, object]] = []
        self.discovered: list[dict[str, object]] = []
        self.created_at = datetime.now(tz=UTC)

    def get_llm_settings_summary(self) -> dict[str, object]:
        return {
            "provider": "openai",
            "model": "gpt-5-mini",
            "has_api_key": True,
            "masked_api_key": "sk-pr********",
            "source": "database",
            "updated_at": self.created_at,
            "provider_supported": True,
            "available_search_languages": ["en", "de"],
            "default_search_languages": ["en", "de"],
        }

    def update_llm_settings(self, **kwargs: object) -> dict[str, object]:
        self.updated.append(kwargs)
        return self.get_llm_settings_summary()

    def discover_llm_provider_models(self, **kwargs: object) -> dict[str, object]:
        self.discovered.append(kwargs)
        return {
            "provider_id": kwargs["provider_id"],
            "models": [
                {
                    "key": f"{kwargs['provider_id']}:gpt-5",
                    "model_id": "gpt-5",
                    "label": "GPT-5",
                    "origin": "catalog",
                }
            ],
        }


def admin_headers() -> dict[str, str]:
    return {
        "X-Data-Genie-User": "admin@example.com",
        "X-Data-Genie-Name": "Admin Example",
        "X-Data-Genie-Admin": "true",
        "X-Data-Genie-Principals": "admin@example.com,group:platform-admins",
    }


def build_actor(email: str = "admin@example.com") -> CurrentActor:
    return CurrentActor(
        email=email,
        display_name="Admin Example",
        identity_provider="development",
        is_admin=True,
        is_auditor=False,
        principal_ids=[f"user:{email}", "group:platform-admins"],
    )


@pytest.mark.parametrize(
    ("method", "json_body", "assert_response"),
    [
        (
            "get",
            None,
            lambda response, service: (
                response.json()["provider"] == "openai"
                and response.json()["masked_api_key"].startswith("sk-pr")
                and response.json()["provider_supported"] is True
            ),
        ),
        (
            "put",
            {
                "provider": "openai",
                "model": "gpt-5-mini",
                "api_key": "sk-proj-secret",
                "available_search_languages": ["en", "de", "fr"],
                "default_search_languages": ["en", "de"],
            },
            lambda response, service: (
                service.updated[0]["provider"] == "openai"
                and service.updated[0]["model"] == "gpt-5-mini"
                and service.updated[0]["api_key"] == "sk-proj-secret"
                and service.updated[0]["available_search_languages"] == ["en", "de", "fr"]
                and service.updated[0]["default_search_languages"] == ["en", "de"]
            ),
        ),
    ],
)
def test_llm_settings_routes_use_service_dependency(
    method: str,
    json_body: dict[str, str] | None,
    assert_response,
) -> None:
    fake_service = FakeAdminSettingsService()
    app.dependency_overrides[admin_settings_service_dependency] = lambda: fake_service
    client = TestClient(app)

    try:
        response = client.request(
            method=method,
            url="/api/admin/settings/llm",
            headers=admin_headers(),
            json=json_body,
        )
    finally:
        app.dependency_overrides.pop(admin_settings_service_dependency, None)

    assert response.status_code == 200
    assert assert_response(response, fake_service)


def test_discover_llm_provider_models_route_uses_service_dependency() -> None:
    fake_service = FakeAdminSettingsService()
    app.dependency_overrides[admin_settings_service_dependency] = lambda: fake_service
    client = TestClient(app)

    try:
        response = client.post(
            "/api/admin/settings/llm-providers/openai/discover-models",
            headers=admin_headers(),
            json={
                "base_url": "https://api.openai.com/v1",
                "api_key": "sk-proj-secret",
            },
        )
    finally:
        app.dependency_overrides.pop(admin_settings_service_dependency, None)

    assert response.status_code == 200
    assert fake_service.discovered == [
        {
            "provider_id": "openai",
            "base_url": "https://api.openai.com/v1",
            "api_key": "sk-proj-secret",
        }
    ]
    assert response.json()["models"][0]["model_id"] == "gpt-5"


def test_admin_settings_service_reads_environment_fallback(monkeypatch) -> None:
    service = AdminSettingsService(session=Mock())
    monkeypatch.setattr(AdminSettingsService, "_get_setting_model", lambda _self, _key: None)

    summary = service.get_llm_settings_summary()

    assert summary["provider"] == "preview"
    assert summary["has_api_key"] is False
    assert summary["available_search_languages"] == ["en", "de"]
    assert summary["default_search_languages"] == ["en", "de"]


def test_admin_settings_service_merges_database_override_with_environment(monkeypatch) -> None:
    session = Mock()
    service = AdminSettingsService(session=session)
    setting = type(
        "Setting",
        (),
        {
            "value_json": {
                "providers": [
                    {
                        "provider_id": "openai",
                        "enabled": True,
                        "base_url": "https://api.openai.com/v1",
                        "api_key": "sk-proj-secret",
                        "allowed_models": [
                            {
                                "key": "openai:gpt-5-mini",
                                "model_id": "gpt-5-mini",
                                "label": "gpt-5-mini",
                                "enabled_for_users": True,
                                "origin": "custom",
                            }
                        ],
                    }
                ],
                "user_model_selection_enabled": False,
                "default_model_key": "openai:gpt-5-mini",
            },
            "updated_at": datetime.now(tz=UTC),
        },
    )()
    monkeypatch.setattr(
        AdminSettingsService,
        "_get_setting_model",
        lambda _self, key: setting if key == "llm.provider_registry.v1" else None,
    )

    resolved = service.get_effective_chat_configuration(
        Settings()
    )

    assert isinstance(resolved, ResolvedChatConfiguration)
    assert resolved.provider == "openai"
    assert resolved.model == "gpt-5-mini"
    assert resolved.api_key == "sk-proj-secret"


def test_admin_settings_service_reads_database_anthropic_configuration(monkeypatch) -> None:
    service = AdminSettingsService(session=Mock())
    setting = type(
        "Setting",
        (),
        {
            "value_json": {
                "providers": [
                    {
                        "provider_id": "anthropic",
                        "enabled": True,
                        "base_url": "https://api.anthropic.com/v1",
                        "api_key": "anthropic-key",
                        "allowed_models": [
                            {
                                "key": "anthropic:claude-3-7-sonnet-latest",
                                "model_id": "claude-3-7-sonnet-latest",
                                "label": "Claude 3.7 Sonnet",
                                "enabled_for_users": True,
                                "origin": "custom",
                            }
                        ],
                    }
                ],
                "user_model_selection_enabled": False,
                "default_model_key": "anthropic:claude-3-7-sonnet-latest",
            },
            "updated_at": datetime.now(tz=UTC),
        },
    )()
    monkeypatch.setattr(
        AdminSettingsService,
        "_get_setting_model",
        lambda _self, key: setting if key == "llm.provider_registry.v1" else None,
    )

    resolved = service.get_effective_chat_configuration(Settings())
    summary = service.get_llm_settings_summary()

    assert resolved.provider == "anthropic"
    assert resolved.api_key == "anthropic-key"
    assert resolved.base_url == "https://api.anthropic.com/v1"
    assert summary["provider_supported"] is True


def test_admin_settings_service_reads_database_openrouter_configuration(monkeypatch) -> None:
    service = AdminSettingsService(session=Mock())
    setting = type(
        "Setting",
        (),
        {
            "value_json": {
                "providers": [
                    {
                        "provider_id": "openrouter",
                        "enabled": True,
                        "base_url": "https://openrouter.ai/api/v1",
                        "api_key": "openrouter-key",
                        "allowed_models": [
                            {
                                "key": "openrouter:openai/gpt-5-mini",
                                "model_id": "openai/gpt-5-mini",
                                "label": "OpenAI GPT-5 Mini",
                                "openrouter_provider_slug": "openai",
                                "enabled_for_users": True,
                                "origin": "custom",
                            }
                        ],
                    }
                ],
                "user_model_selection_enabled": False,
                "default_model_key": "openrouter:openai/gpt-5-mini",
            },
            "updated_at": datetime.now(tz=UTC),
        },
    )()
    monkeypatch.setattr(
        AdminSettingsService,
        "_get_setting_model",
        lambda _self, key: setting if key == "llm.provider_registry.v1" else None,
    )

    resolved = service.get_effective_chat_configuration(Settings())
    summary = service.get_llm_settings_summary()

    assert resolved.provider == "openrouter"
    assert resolved.api_key == "openrouter-key"
    assert resolved.base_url == "https://openrouter.ai/api/v1"
    assert resolved.openrouter_provider_slug == "openai"
    assert summary["provider_supported"] is True


def test_admin_settings_service_embedding_summary_supports_openrouter(monkeypatch) -> None:
    session = Mock()
    service = AdminSettingsService(session=session)
    setting = type(
        "Setting",
        (),
        {
            "value_json": {
                "provider_id": "openrouter",
                "base_url": "https://openrouter.ai/api/v1",
                "api_key": "env:DATA_GENIE_TEST_OPENROUTER_EMBED_API_KEY",
                "model_id": "openai/text-embedding-3-small",
                "timeout_seconds": 22,
            },
            "updated_at": datetime.now(tz=UTC),
        },
    )()
    monkeypatch.setattr(
        AdminSettingsService,
        "_get_setting_model",
        lambda _self, key: setting if key == "embedding.runtime_config.v1" else None,
    )
    monkeypatch.setenv("DATA_GENIE_TEST_OPENROUTER_EMBED_API_KEY", "env-openrouter-key")

    summary = service.get_embedding_settings_summary()
    resolved = service.resolve_embedding_runtime_configuration()

    assert summary["provider_id"] == "openrouter"
    assert summary["api_key_reference"] == "env:DATA_GENIE_TEST_OPENROUTER_EMBED_API_KEY"
    assert summary["has_secret"] is True
    assert resolved.provider_id == "openrouter"
    assert resolved.base_url == "https://openrouter.ai/api/v1"
    assert resolved.model_id == "openai/text-embedding-3-small"


def test_admin_settings_service_resolves_env_references_for_database_embedding_config(monkeypatch) -> None:
    session = Mock()
    service = AdminSettingsService(session=session)
    setting = type(
        "Setting",
        (),
        {
            "value_json": {
                "provider_id": "env:DATA_GENIE_TEST_EMBED_PROVIDER",
                "base_url": "env:DATA_GENIE_TEST_EMBED_BASE_URL",
                "api_key": "env:DATA_GENIE_TEST_EMBED_API_KEY",
                "model_id": "env:DATA_GENIE_TEST_EMBED_MODEL",
                "timeout_seconds": "env:DATA_GENIE_TEST_EMBED_TIMEOUT",
            },
            "updated_at": datetime.now(tz=UTC),
        },
    )()
    monkeypatch.setattr(
        AdminSettingsService,
        "_get_setting_model",
        lambda _self, key: setting if key == "embedding.runtime_config.v1" else None,
    )
    monkeypatch.setenv("DATA_GENIE_TEST_EMBED_PROVIDER", "openai")
    monkeypatch.setenv("DATA_GENIE_TEST_EMBED_BASE_URL", "https://api.openai.com/v1")
    monkeypatch.setenv("DATA_GENIE_TEST_EMBED_API_KEY", "env-embed-key")
    monkeypatch.setenv("DATA_GENIE_TEST_EMBED_MODEL", "text-embedding-3-small")
    monkeypatch.setenv("DATA_GENIE_TEST_EMBED_TIMEOUT", "18")

    resolved = service.resolve_embedding_runtime_configuration()

    assert resolved.provider_id == "openai"
    assert resolved.base_url == "https://api.openai.com/v1"
    assert resolved.api_key == "env-embed-key"
    assert resolved.model_id == "text-embedding-3-small"
    assert resolved.timeout_seconds == 18.0


def test_admin_settings_service_embedding_summary_exposes_api_key_reference(monkeypatch) -> None:
    session = Mock()
    service = AdminSettingsService(session=session)
    setting = type(
        "Setting",
        (),
        {
            "value_json": {
                "provider_id": "openai",
                "base_url": "https://api.openai.com/v1",
                "api_key": "env:DATA_GENIE_TEST_EMBED_API_KEY",
                "model_id": "text-embedding-3-small",
                "timeout_seconds": 22,
            },
            "updated_at": datetime.now(tz=UTC),
        },
    )()
    monkeypatch.setattr(
        AdminSettingsService,
        "_get_setting_model",
        lambda _self, key: setting if key == "embedding.runtime_config.v1" else None,
    )
    monkeypatch.setenv("DATA_GENIE_TEST_EMBED_API_KEY", "env-embed-key")

    summary = service.get_embedding_settings_summary()

    assert summary["provider_id"] == "openai"
    assert summary["api_key_reference"] == "env:DATA_GENIE_TEST_EMBED_API_KEY"
    assert summary["has_secret"] is True
    masked_secret = cast(str, summary["masked_secret"])
    assert masked_secret.startswith("env-e")


def test_admin_settings_service_embedding_summary_defaults_to_disabled_without_database_config(monkeypatch) -> None:
    session = Mock()
    service = AdminSettingsService(session=session)
    monkeypatch.setattr(AdminSettingsService, "_get_setting_model", lambda _self, _key: None)

    summary = service.get_embedding_settings_summary()

    assert summary["provider_id"] == "disabled"
    assert summary["base_url"] is None
    assert summary["api_key_reference"] is None
    assert summary["has_secret"] is False
    assert summary["masked_secret"] is None
    assert summary["model_id"] is None
    assert summary["timeout_seconds"] == 30.0
    assert summary["source"] == "defaults"


def test_admin_settings_service_embedding_runtime_defaults_to_disabled_without_database_config(monkeypatch) -> None:
    session = Mock()
    service = AdminSettingsService(session=session)
    monkeypatch.setattr(AdminSettingsService, "_get_setting_model", lambda _self, _key: None)

    resolved = service.resolve_embedding_runtime_configuration()

    assert resolved.provider_id == "disabled"
    assert resolved.model_id is None
    assert resolved.api_key is None
    assert resolved.base_url is None
    assert resolved.timeout_seconds == 30.0
    assert resolved.source == "defaults"


def test_admin_settings_service_resolves_env_references_for_database_llm_secret(monkeypatch) -> None:
    session = Mock()
    service = AdminSettingsService(session=session)
    setting = type(
        "Setting",
        (),
        {
            "value_json": {
                "providers": [
                    {
                        "provider_id": "openai",
                        "enabled": True,
                        "base_url": "https://api.openai.com/v1",
                        "api_key": "env:DATA_GENIE_TEST_LLM_API_KEY",
                        "allowed_models": [
                            {
                                "key": "openai:gpt-5-mini",
                                "model_id": "gpt-5-mini",
                                "label": "gpt-5-mini",
                                "enabled_for_users": True,
                                "origin": "custom",
                            }
                        ],
                    }
                ],
                "user_model_selection_enabled": False,
                "default_model_key": "openai:gpt-5-mini",
            },
            "updated_at": datetime.now(tz=UTC),
        },
    )()
    monkeypatch.setattr(
        AdminSettingsService,
        "_get_setting_model",
        lambda _self, key: setting if key == "llm.provider_registry.v1" else None,
    )
    monkeypatch.setenv("DATA_GENIE_TEST_LLM_API_KEY", "env-llm-key")

    resolved = service.get_effective_chat_configuration(
        Settings()
    )

    assert resolved.provider == "openai"
    assert resolved.model == "gpt-5-mini"
    assert resolved.api_key == "env-llm-key"


def test_admin_settings_service_infers_default_model_when_registry_default_is_missing(monkeypatch) -> None:
    session = Mock()
    service = AdminSettingsService(session=session)
    setting = type(
        "Setting",
        (),
        {
            "value_json": {
                "providers": [
                    {
                        "provider_id": "openai",
                        "enabled": True,
                        "base_url": "https://api.openai.com/v1",
                        "api_key": "sk-proj-secret",
                        "allowed_models": [
                            {
                                "key": "openai:gpt-5.4-mini",
                                "model_id": "gpt-5.4-mini",
                                "label": "gpt-5.4-mini",
                                "enabled_for_users": False,
                                "origin": "custom",
                            }
                        ],
                    }
                ],
                "user_model_selection_enabled": False,
                "default_model_key": None,
            },
            "updated_at": datetime.now(tz=UTC),
        },
    )()
    monkeypatch.setattr(
        AdminSettingsService,
        "_get_setting_model",
        lambda _self, key: setting if key == "llm.provider_registry.v1" else None,
    )

    summary = service.get_chat_settings_summary()
    resolved = service.get_effective_chat_configuration(Settings())
    runtime = service.resolve_chat_runtime_configuration(model_key=None)

    assert summary["default_model_key"] == "openai:gpt-5.4-mini"
    assert resolved.provider == "openai"
    assert resolved.model == "gpt-5.4-mini"
    assert resolved.api_key == "sk-proj-secret"
    assert runtime.key == "openai:gpt-5.4-mini"
    assert runtime.configuration.provider == "openai"
    assert runtime.configuration.model == "gpt-5.4-mini"


def test_admin_settings_service_requires_api_key_on_first_save(monkeypatch) -> None:
    session = Mock()
    service = AdminSettingsService(session=session)
    monkeypatch.setattr(AdminSettingsService, "_get_setting_model", lambda _self, _key: None)
    monkeypatch.setattr(
        "app.admin_settings.service.ensure_actor_persisted",
        lambda _session, actor: type("Actor", (), {"email": actor.email, "user_id": uuid4()})(),
    )

    actor = build_actor()

    try:
        service.update_llm_settings(
            provider="openai",
            model="gpt-5-mini",
            api_key=None,
            available_search_languages=["en", "de"],
            default_search_languages=["en", "de"],
            actor=actor,
            request_id="req-1",
        )
    except Exception as exc:
        assert "resolvable secret" in str(exc)
    else:
        raise AssertionError("Expected update_llm_settings to reject missing initial API key.")


def test_admin_settings_service_accepts_hungarian_search_language(monkeypatch) -> None:
    session = Mock()
    service = AdminSettingsService(session=session)
    settings_by_key: dict[str, object] = {}

    def fake_get_setting_model(_self, setting_key: str):
        return settings_by_key.get(setting_key)

    monkeypatch.setattr(AdminSettingsService, "_get_setting_model", fake_get_setting_model)
    monkeypatch.setattr(
        "app.admin_settings.service.ensure_actor_persisted",
        lambda _session, actor: type("Actor", (), {"email": actor.email, "user_id": uuid4()})(),
    )
    monkeypatch.setattr(
        session,
        "add",
        lambda value: settings_by_key.__setitem__(setting_key, value)
        if isinstance((setting_key := getattr(value, "setting_key", None)), str)
        else None,
    )

    actor = build_actor()

    summary = service.update_llm_settings(
        provider="openai",
        model="gpt-5-mini",
        api_key="sk-proj-secret",
        available_search_languages=["en", "de", "hu"],
        default_search_languages=["hu"],
        actor=actor,
        request_id="req-1",
    )

    assert summary["available_search_languages"] == ["en", "de", "hu"]
    assert summary["default_search_languages"] == ["hu"]


def test_discover_provider_models_filters_non_chat_entries() -> None:
    class FakeTransport:
        def request(self, *, method: str, url: str, headers: dict[str, str], body: bytes | None):
            assert method == "GET"
            assert url == "https://api.openai.com/v1/models"
            assert headers["Authorization"] == "Bearer sk-proj-secret"
            return 200, b'{"data":[{"id":"gpt-5","created":1735689600},{"id":"text-embedding-3-large"},{"id":"dall-e-3"},{"id":"gpt-4.1-mini","created":1704067200}]}'

    models = discover_provider_models(
        provider_id="openai",
        base_url="https://api.openai.com/v1",
        api_key="sk-proj-secret",
        transport=FakeTransport(),
    )

    assert [model["model_id"] for model in models] == ["gpt-5", "gpt-4.1-mini"]
    assert models[0]["origin"] == "catalog"
    assert models[0]["released_at"] is not None


def test_admin_settings_service_discovery_uses_saved_secret_when_request_secret_is_missing(monkeypatch) -> None:
    service = AdminSettingsService(session=Mock())
    setting = type(
        "Setting",
        (),
        {
            "value_json": {
                "providers": [
                    {
                        "provider_id": "openai",
                        "enabled": True,
                        "base_url": "https://api.openai.com/v1",
                        "api_key": "sk-proj-secret",
                        "allowed_models": [],
                    }
                ]
            },
            "updated_at": datetime.now(tz=UTC),
        },
    )()
    monkeypatch.setattr(
        AdminSettingsService,
        "_get_setting_model",
        lambda _self, key: setting if key == "llm.provider_registry.v1" else None,
    )
    monkeypatch.setattr(
        "app.admin_settings.service.discover_provider_models",
        lambda **kwargs: [
            {
                "key": f"{kwargs['provider_id']}:gpt-5",
                "model_id": "gpt-5",
                "label": "GPT-5",
                "origin": "catalog",
            }
        ] if kwargs["api_key"] == "sk-proj-secret" else [],
    )

    summary = service.discover_llm_provider_models(
        provider_id="openai",
        base_url=None,
        api_key=None,
    )

    assert summary["provider_id"] == "openai"
    models = cast(list[dict[str, object]], summary["models"])
    assert models[0]["model_id"] == "gpt-5"
