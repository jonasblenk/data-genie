from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
import os
from typing import Any, TypedDict, cast

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.approvals.transport import UrlLibHttpTransport
from app.admin_settings.provider_catalog import (
    embedding_provider_ids,
    is_embedding_runtime_supported_provider,
    is_runtime_supported_provider,
    managed_provider_ids,
    provider_catalog_entry,
    provider_label,
)
from app.admin_settings.provider_model_discovery import (
    ProviderModelDiscoveryError,
    discover_provider_models,
)
from app.admin_settings.schemas import (
    DiscoverLlmProviderModelsSummary,
    EmbeddingProviderId,
    EmbeddingSettingsSummary,
    LlmAllowedModelInput,
    LlmProviderRegistrySummary,
    LlmSettingsSummary,
    LlmProviderUpdateRecord,
    SearchLanguageSettingsSummary,
)
from app.auth.service import CurrentActor, ensure_actor_persisted
from app.chat.providers import ResolvedChatConfiguration, supports_provider_web_search
from app.chat.search_languages import SUPPORTED_SEARCH_LANGUAGE_IDS, resolve_search_language_settings
from app.config import Settings, get_settings
from app.db.models import AppSetting, AuditActorType, AuditEvent, AuditSeverity
from app.embeddings import EMBEDDING_VECTOR_DIMENSIONS
from data_genie_shared.config_refs import ConfigReferenceError, parse_env_reference, resolve_float_value, resolve_string_value
from data_genie_shared.parsing import read_float as _read_float, read_string as _read_string, read_string_list as _read_string_list


LLM_PROVIDER_REGISTRY_SETTING_KEY = "llm.provider_registry.v1"
SEARCH_LANGUAGE_SETTING_KEY = "search.language_config"
EMBEDDING_SETTING_KEY = "embedding.runtime_config.v1"


class AllowedModelRecord(TypedDict):
    key: str
    model_id: str
    label: str
    openrouter_provider_slug: str | None
    enabled_for_users: bool
    is_default: bool
    origin: str


class ProviderSummaryRecord(TypedDict):
    provider_id: str
    enabled: bool
    runtime_supported: bool
    display_name: str
    base_url: str | None
    api_key_reference: str | None
    has_secret: bool
    masked_secret: str | None
    allowed_models: list[AllowedModelRecord]
    updated_at: object


class SelectableModelRecord(TypedDict):
    key: str
    provider_id: str
    model_id: str
    label: str
    openrouter_provider_slug: str | None
    supports_web_search: bool


class NormalizedProviderUpdateRecord(TypedDict):
    provider_id: str
    enabled: bool
    base_url: str
    api_key: str | None
    allowed_models: list[AllowedModelRecord]
    resolved_secret: str | None


@dataclass(frozen=True, slots=True)
class ResolvedProviderSecret:
    source: str
    env_var_name: str | None
    value: str | None


@dataclass(frozen=True, slots=True)
class ResolvedEmbeddingConfiguration:
    provider_id: str
    model_id: str | None
    api_key: str | None
    base_url: str | None
    timeout_seconds: float
    source: str


@dataclass(frozen=True, slots=True)
class ChatSelectableModel:
    key: str
    provider_id: str
    model_id: str
    label: str
    openrouter_provider_slug: str | None = None


@dataclass(frozen=True, slots=True)
class ResolvedChatRuntimeConfiguration:
    key: str | None
    available_models: tuple[ChatSelectableModel, ...]
    user_model_selection_enabled: bool
    configuration: ResolvedChatConfiguration


@dataclass(slots=True)
class AdminSettingsService:
    session: Session

    def get_llm_settings_summary(self) -> LlmSettingsSummary:
        summary = self.get_llm_provider_registry_summary()
        providers = cast(list[ProviderSummaryRecord], [provider.model_dump(mode="python") for provider in summary.providers])
        default_key = summary.default_model_key
        selected_provider = None
        selected_model = None
        masked_secret = None
        provider_supported = False
        for provider in providers:
            for model in provider["allowed_models"]:
                if model["key"] == default_key:
                    selected_provider = provider["provider_id"]
                    selected_model = model["model_id"]
                    masked_secret = provider["masked_secret"]
                    provider_supported = bool(provider["runtime_supported"])
                    break
            if selected_provider is not None:
                break
        source = "database" if any(provider["has_secret"] for provider in providers) else "defaults"
        return LlmSettingsSummary.model_validate({
            "provider": selected_provider or "preview",
            "model": selected_model,
            "has_api_key": masked_secret is not None,
            "masked_api_key": masked_secret,
            "source": source,
            "updated_at": None,
            "provider_supported": provider_supported,
            "available_search_languages": summary.available_search_languages,
            "default_search_languages": summary.default_search_languages,
        })

    def update_llm_settings(
        self,
        *,
        provider: str,
        model: str,
        api_key: str | None,
        available_search_languages: list[str],
        default_search_languages: list[str],
        actor: CurrentActor,
        request_id: str,
    ) -> LlmSettingsSummary:
        provider_id = provider.strip().lower()
        if provider_id not in managed_provider_ids():
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Unsupported LLM provider.")
        return self.update_llm_provider_registry(
            providers=[
                LlmProviderUpdateRecord(
                    provider_id=provider_id,  # type: ignore[arg-type]
                    enabled=True,
                    base_url=_default_base_url(provider_id),
                    api_key=api_key,
                    allowed_models=[
                        LlmAllowedModelInput(
                            key=f"{provider_id}:{model.strip()}",
                            model_id=model.strip(),
                            label=model.strip(),
                            enabled_for_users=True,
                            origin="custom",
                        )
                    ],
                ),
                *[
                    LlmProviderUpdateRecord(
                        provider_id=other_provider_id,  # type: ignore[arg-type]
                        enabled=False,
                        base_url=_default_base_url(other_provider_id),
                        api_key=None,
                        allowed_models=[],
                    )
                    for other_provider_id in managed_provider_ids()
                    if other_provider_id != provider_id
                ],
            ],
            user_model_selection_enabled=False,
            default_model_key=f"{provider_id}:{model.strip()}",
            available_search_languages=available_search_languages,
            default_search_languages=default_search_languages,
            actor=actor,
            request_id=request_id,
        )

    def get_llm_provider_registry_summary(self) -> LlmProviderRegistrySummary:
        settings = get_settings()
        registry_setting = self._get_or_migrate_llm_provider_registry_setting(settings)
        search_language_settings = self.get_search_language_settings_summary()
        available_search_languages = list(search_language_settings.available_search_languages)
        default_search_languages = list(search_language_settings.default_search_languages)
        registry = self._read_registry_value_json(registry_setting)
        provider_entries = registry.get("providers") if isinstance(registry, dict) else None
        provider_map = (
            {
                entry["provider_id"]: entry
                for entry in provider_entries
                if isinstance(entry, dict) and isinstance(entry.get("provider_id"), str)
            }
            if isinstance(provider_entries, list)
            else {}
        )

        providers: list[ProviderSummaryRecord] = []
        default_model_key = _resolve_default_model_key(
            providers=provider_entries if isinstance(provider_entries, list) else [],
            default_model_key=_read_string(registry.get("default_model_key")) if isinstance(registry, dict) else None,
        )
        for provider_id in managed_provider_ids():
            provider_value = provider_map.get(provider_id, {})
            raw_api_key = _read_string(provider_value.get("api_key"))
            secret = self._resolve_provider_secret(
                database_value=raw_api_key,
                provider_id=provider_id,
            )
            models = _normalize_model_records(provider_value.get("allowed_models"), default_model_key)
            providers.append(
                {
                    "provider_id": provider_id,
                    "enabled": bool(provider_value.get("enabled")),
                    "runtime_supported": is_runtime_supported_provider(provider_id),
                    "display_name": provider_label(provider_id),
                    "base_url": _read_string(provider_value.get("base_url")) or _default_base_url(provider_id),
                    "api_key_reference": raw_api_key if parse_env_reference(raw_api_key) else (
                        f"env:{secret.env_var_name}" if secret.source == "environment" and secret.env_var_name else None
                    ),
                    "has_secret": bool(secret.value),
                    "masked_secret": _mask_secret(secret.value),
                    "allowed_models": models,
                    "updated_at": _read_setting_updated_at(registry_setting),
                }
            )

        return LlmProviderRegistrySummary.model_validate({
            "providers": providers,
            "user_model_selection_enabled": bool(registry.get("user_model_selection_enabled")) if isinstance(registry, dict) else False,
            "default_model_key": default_model_key,
            "available_search_languages": list(available_search_languages),
            "default_search_languages": list(default_search_languages),
        })

    def update_llm_provider_registry(
        self,
        *,
        providers: list[LlmProviderUpdateRecord],
        user_model_selection_enabled: bool,
        default_model_key: str | None,
        available_search_languages: list[str],
        default_search_languages: list[str],
        actor: CurrentActor,
        request_id: str,
    ) -> LlmProviderRegistrySummary:
        persisted_actor = ensure_actor_persisted(self.session, actor)
        normalized_available = _validate_search_language_list(
            available_search_languages,
            field_name="available_search_languages",
        )
        normalized_default = _validate_search_language_list(
            default_search_languages,
            field_name="default_search_languages",
        )
        resolved_available, resolved_default = resolve_search_language_settings(
            available_search_languages=normalized_available,
            default_search_languages=normalized_default,
        )
        existing_setting = self._get_or_migrate_llm_provider_registry_setting(get_settings())
        existing_registry = self._read_registry_value_json(existing_setting)
        existing_provider_map = _provider_map(existing_registry)

        next_provider_payload: list[ProviderSummaryRecord] = []
        seen_provider_ids: set[str] = set()
        all_model_keys: set[str] = set()
        enabled_provider_ids: list[str] = []
        changed_provider_ids: list[str] = []

        for provider in providers:
            if provider.provider_id in seen_provider_ids:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Duplicate provider entry.",
                )
            seen_provider_ids.add(provider.provider_id)
            existing_provider = existing_provider_map.get(provider.provider_id, {})
            normalized_provider_payload = _normalize_provider_update_record(
                provider,
                existing_provider=existing_provider,
                all_model_keys=all_model_keys,
            )
            if normalized_provider_payload["enabled"]:
                if not is_runtime_supported_provider(str(normalized_provider_payload["provider_id"])):
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="Provider is not runtime-supported yet.",
                    )
                if not _read_string(normalized_provider_payload.get("resolved_secret")):
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="Enabled provider requires a resolvable secret.",
                    )
                enabled_provider_ids.append(provider.provider_id)
            if normalized_provider_payload != existing_provider:
                changed_provider_ids.append(provider.provider_id)
            next_provider_payload.append(
                ProviderSummaryRecord(
                    provider_id=normalized_provider_payload["provider_id"],
                    enabled=normalized_provider_payload["enabled"],
                    runtime_supported=is_runtime_supported_provider(provider.provider_id),
                    display_name=provider_label(provider.provider_id),
                    base_url=normalized_provider_payload["base_url"],
                    api_key_reference=None,
                    has_secret=bool(_read_string(normalized_provider_payload["api_key"])),
                    masked_secret=_mask_secret(_read_string(normalized_provider_payload["api_key"])),
                    allowed_models=cast(list[AllowedModelRecord], normalized_provider_payload["allowed_models"]),
                    updated_at=_read_setting_updated_at(existing_setting),
                )
            )

        default_model_key = _resolve_default_model_key(
            providers=next_provider_payload,
            default_model_key=default_model_key,
        )

        if default_model_key is not None and default_model_key not in all_model_keys:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Default model key is invalid.",
            )

        if default_model_key is not None:
            matched_provider = _find_provider_for_model(next_provider_payload, default_model_key)
            if matched_provider is None or not matched_provider.get("enabled"):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Default model must belong to an enabled provider.",
                )

        if user_model_selection_enabled:
            selectable_models = _list_selectable_models(next_provider_payload)
            if default_model_key is not None and default_model_key not in {model["key"] for model in selectable_models}:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Default model must be user-selectable when selection is enabled.",
                )

        registry_payload = {
            "providers": next_provider_payload,
            "user_model_selection_enabled": user_model_selection_enabled,
            "default_model_key": default_model_key,
        }
        self._upsert_setting(
            LLM_PROVIDER_REGISTRY_SETTING_KEY,
            value_json=registry_payload,
            updated_by_user_id=persisted_actor.user_id,
        )
        self._upsert_setting(
            SEARCH_LANGUAGE_SETTING_KEY,
            value_json={
                "available_search_languages": list(resolved_available),
                "default_search_languages": list(resolved_default),
            },
            updated_by_user_id=persisted_actor.user_id,
        )
        self.session.add(
            AuditEvent(
                event_name="admin.llm_provider_registry.updated",
                actor_type=AuditActorType.USER,
                actor_id=persisted_actor.email,
                severity=AuditSeverity.INFO,
                request_id=request_id,
                target_type="app_setting",
                target_id=LLM_PROVIDER_REGISTRY_SETTING_KEY,
                metadata_json={
                    "changed_provider_ids": changed_provider_ids,
                    "enabled_provider_ids": enabled_provider_ids,
                    "default_model_key": default_model_key,
                    "user_model_selection_enabled": user_model_selection_enabled,
                    "providers_with_secret_updates": [
                        provider.provider_id for provider in providers if provider.api_key is not None
                    ],
                },
            )
        )
        self.session.commit()
        return self.get_llm_provider_registry_summary()

    def discover_llm_provider_models(
        self,
        *,
        provider_id: str,
        base_url: str | None,
        api_key: str | None,
    ) -> DiscoverLlmProviderModelsSummary:
        normalized_provider_id = provider_id.strip().lower()
        if normalized_provider_id not in managed_provider_ids():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Unsupported LLM provider.",
            )

        registry = self._read_registry_value_json(self._get_or_migrate_llm_provider_registry_setting(get_settings()))
        existing_provider = _provider_map(registry).get(normalized_provider_id, {})
        discovery_base_url = _read_string(base_url) or _read_string(existing_provider.get("base_url")) or _default_base_url(normalized_provider_id)
        discovery_secret = self._resolve_provider_secret(
            database_value=_read_string(api_key) or _read_string(existing_provider.get("api_key")),
            provider_id=normalized_provider_id,
        )
        if not discovery_secret.value:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Provider model discovery requires a resolvable secret.",
            )

        try:
            models = discover_provider_models(
                provider_id=normalized_provider_id,
                base_url=discovery_base_url,
                api_key=discovery_secret.value,
                transport=UrlLibHttpTransport(),
            )
        except ProviderModelDiscoveryError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=str(exc),
            ) from exc

        return DiscoverLlmProviderModelsSummary.model_validate({
            "provider_id": normalized_provider_id,
            "models": models,
        })

    def get_embedding_settings_summary(self) -> EmbeddingSettingsSummary:
        setting = self._get_setting_model(EMBEDDING_SETTING_KEY)
        if setting is None:
            return EmbeddingSettingsSummary.model_validate({
                "provider_id": "disabled",
                "base_url": None,
                "api_key_reference": None,
                "has_secret": False,
                "masked_secret": None,
                "model_id": None,
                "timeout_seconds": 30.0,
                "updated_at": None,
                "source": "defaults",
            })

        value_json = setting.value_json if isinstance(setting.value_json, dict) else {}
        provider_id = _read_string(value_json.get("provider_id")) or "disabled"
        raw_api_key = _read_string(value_json.get("api_key"))
        secret = self._resolve_provider_secret(
            database_value=raw_api_key,
            provider_id=provider_id,
            embedding_mode=True,
        )
        return EmbeddingSettingsSummary.model_validate({
            "provider_id": provider_id,
            "base_url": _read_string(value_json.get("base_url")) or _default_embedding_base_url(provider_id),
            "api_key_reference": raw_api_key if parse_env_reference(raw_api_key) else None,
            "has_secret": bool(secret.value),
            "masked_secret": _mask_secret(secret.value),
            "model_id": _read_string(value_json.get("model_id")),
            "timeout_seconds": float(value_json.get("timeout_seconds", 30.0)),
            "updated_at": _read_setting_updated_at(setting),
            "source": "database",
        })

    def update_embedding_settings(
        self,
        *,
        provider_id: EmbeddingProviderId,
        base_url: str | None,
        api_key: str | None,
        model_id: str | None,
        timeout_seconds: float,
        actor: CurrentActor,
        request_id: str,
    ) -> EmbeddingSettingsSummary:
        if provider_id not in embedding_provider_ids():
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Unsupported embedding provider.")
        persisted_actor = ensure_actor_persisted(self.session, actor)
        existing_setting = self._get_setting_model(EMBEDDING_SETTING_KEY)
        existing_value = existing_setting.value_json if existing_setting is not None and isinstance(existing_setting.value_json, dict) else {}
        if provider_id != "disabled" and not is_embedding_runtime_supported_provider(provider_id):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Embedding provider is not supported yet.",
            )
        normalized_api_key = _read_string(api_key) or _read_string(existing_value.get("api_key"))
        normalized_model_id = _read_string(model_id)
        if provider_id == "disabled":
            normalized_api_key = None
            normalized_model_id = None
        else:
            try:
                resolved_api_key = resolve_string_value(normalized_api_key, allow_none=False)
            except ConfigReferenceError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Embedding provider requires a resolvable secret.",
                ) from exc
            if not resolved_api_key:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Embedding provider requires a resolvable secret.",
                )
            if not normalized_model_id:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Embedding model is required.",
                )
        payload = {
            "provider_id": provider_id,
            "base_url": _read_string(base_url) or _default_embedding_base_url(provider_id),
            "api_key": normalized_api_key,
            "model_id": normalized_model_id,
            "timeout_seconds": timeout_seconds,
        }
        self._upsert_setting(
            EMBEDDING_SETTING_KEY,
            value_json=payload,
            updated_by_user_id=persisted_actor.user_id,
        )
        self.session.add(
            AuditEvent(
                event_name="admin.embedding_config.updated",
                actor_type=AuditActorType.USER,
                actor_id=persisted_actor.email,
                severity=AuditSeverity.INFO,
                request_id=request_id,
                target_type="app_setting",
                target_id=EMBEDDING_SETTING_KEY,
                metadata_json={
                    "provider_id": provider_id,
                    "secret_updated": api_key is not None,
                    "vector_dimensions": EMBEDDING_VECTOR_DIMENSIONS,
                },
            )
        )
        self.session.commit()
        return self.get_embedding_settings_summary()

    def get_search_language_settings_summary(self) -> SearchLanguageSettingsSummary:
        setting = self._get_setting_model(SEARCH_LANGUAGE_SETTING_KEY)
        value_json = setting.value_json if setting is not None and isinstance(setting.value_json, dict) else {}
        available_search_languages, default_search_languages = resolve_search_language_settings(
            available_search_languages=_read_string_list(value_json.get("available_search_languages")),
            default_search_languages=_read_string_list(value_json.get("default_search_languages")),
        )
        return SearchLanguageSettingsSummary.model_validate({
            "available_search_languages": list(available_search_languages),
            "default_search_languages": list(default_search_languages),
        })

    def get_chat_settings_summary(self) -> dict[str, object]:
        summary = self.get_llm_provider_registry_summary()
        providers = cast(list[ProviderSummaryRecord], [provider.model_dump(mode="python") for provider in summary.providers])
        selectable_models = _list_selectable_models(providers)
        effective_configuration = self.get_effective_chat_configuration()
        return {
            "user_model_selection_enabled": bool(summary.user_model_selection_enabled),
            "default_model_key": summary.default_model_key,
            "available_models": selectable_models,
            "general_web_search_supported": (
                any(bool(model["supports_web_search"]) for model in selectable_models)
                or supports_provider_web_search(effective_configuration.provider, effective_configuration.model)
            ),
        }

    def resolve_chat_runtime_configuration(
        self,
        *,
        model_key: str | None,
        actor: CurrentActor | None = None,
    ) -> ResolvedChatRuntimeConfiguration:
        settings = get_settings()
        registry = self._read_registry_value_json(
            self._get_or_migrate_llm_provider_registry_setting(settings)
        )
        default_model_key = _resolve_default_model_key(
            providers=cast(list[ProviderSummaryRecord], registry.get("providers")) if isinstance(registry.get("providers"), list) else [],
            default_model_key=_read_string(registry.get("default_model_key")),
        )
        provider_map = _provider_map(registry)
        summary = self.get_llm_provider_registry_summary()
        providers = cast(list[ProviderSummaryRecord], [provider.model_dump(mode="python") for provider in summary.providers])
        available_models = tuple(
            ChatSelectableModel(
                key=model["key"],
                provider_id=model["provider_id"],
                model_id=model["model_id"],
                label=model["label"],
                openrouter_provider_slug=_read_string(model.get("openrouter_provider_slug")),
            )
            for model in _list_selectable_models(providers)
        )
        registry_setting = self._get_setting_model(LLM_PROVIDER_REGISTRY_SETTING_KEY)
        if registry_setting is None and not summary.default_model_key:
            return ResolvedChatRuntimeConfiguration(
                key=None,
                available_models=available_models,
                user_model_selection_enabled=False,
                configuration=self.get_effective_chat_configuration(settings),
            )
        selected_key = model_key or default_model_key
        if selected_key is None:
            return ResolvedChatRuntimeConfiguration(
                key=None,
                available_models=available_models,
                user_model_selection_enabled=bool(summary.user_model_selection_enabled),
                configuration=ResolvedChatConfiguration(
                    provider="preview",
                    model=None,
                    api_key=None,
                    base_url=_default_base_url("openai"),
                    temperature=settings.chat_temperature,
                    timeout_seconds=settings.chat_request_timeout_seconds,
                    openrouter_provider_slug=None,
                ),
            )
        selected_model = next((model for model in available_models if model.key == selected_key), None)
        if selected_model is None and model_key is None:
            selected_model = _find_runtime_model(providers, selected_key)
        if selected_model is None:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Selected model is not allowed.")
        provider_summary = next(
            (provider for provider in providers if provider["provider_id"] == selected_model.provider_id),
            None,
        )
        if provider_summary is None or not provider_summary["enabled"]:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Selected provider is disabled.")
        secret = self._resolve_provider_secret(
            database_value=_read_string(provider_map.get(selected_model.provider_id, {}).get("api_key")),
            provider_id=selected_model.provider_id,
        )
        if not secret.value:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Selected provider secret is unavailable.")
        return ResolvedChatRuntimeConfiguration(
            key=selected_model.key,
            available_models=available_models,
            user_model_selection_enabled=bool(summary.user_model_selection_enabled),
            configuration=ResolvedChatConfiguration(
                provider=selected_model.provider_id,
                model=selected_model.model_id,
                api_key=secret.value,
                base_url=_read_string(provider_summary.get("base_url")) or _default_base_url(selected_model.provider_id),
                temperature=settings.chat_temperature,
                timeout_seconds=settings.chat_request_timeout_seconds,
                openrouter_provider_slug=selected_model.openrouter_provider_slug,
            ),
        )

    def get_effective_chat_configuration(
        self,
        settings: Settings | None = None,
    ) -> ResolvedChatConfiguration:
        resolved_settings = settings or get_settings()
        registry = self._read_registry_value_json(
            self._get_or_migrate_llm_provider_registry_setting(resolved_settings)
        )
        default_model_key = _resolve_default_model_key(
            providers=cast(list[ProviderSummaryRecord], registry.get("providers")) if isinstance(registry.get("providers"), list) else [],
            default_model_key=_read_string(registry.get("default_model_key")),
        )
        selected_provider = _find_provider_for_model(
            cast(list[ProviderSummaryRecord], registry.get("providers")) if isinstance(registry.get("providers"), list) else [],
            default_model_key,
        ) if default_model_key else None

        provider = (
            _read_string(selected_provider.get("provider_id")) if selected_provider is not None else None
        ) or "preview"
        model = None
        openrouter_provider_slug = None
        if default_model_key is not None:
            for entry in selected_provider.get("allowed_models", []) if isinstance(selected_provider, dict) else []:
                if isinstance(entry, dict) and _read_string(entry.get("key")) == default_model_key:
                    model = _read_string(entry.get("model_id"))
                    openrouter_provider_slug = _read_string(entry.get("openrouter_provider_slug"))
                    break
        api_key = None
        if isinstance(selected_provider, dict):
            api_key = self._resolve_provider_secret(
                database_value=_read_string(selected_provider.get("api_key")),
                provider_id=provider,
            ).value

        return ResolvedChatConfiguration(
            provider=provider,
            model=model,
            api_key=api_key,
            base_url=_default_base_url(provider),
            temperature=resolved_settings.chat_temperature,
            timeout_seconds=resolved_settings.chat_request_timeout_seconds,
            openrouter_provider_slug=openrouter_provider_slug,
        )

    def resolve_embedding_runtime_configuration(self) -> ResolvedEmbeddingConfiguration:
        setting = self._get_setting_model(EMBEDDING_SETTING_KEY)
        if setting is None:
            summary = self.get_embedding_settings_summary()
            summary_provider_id = summary.provider_id
            summary_timeout_seconds = summary.timeout_seconds
            summary_source = summary.source
            if summary_provider_id == "disabled":
                return ResolvedEmbeddingConfiguration(
                    provider_id="disabled",
                    model_id=None,
                    api_key=None,
                    base_url=None,
                    timeout_seconds=summary_timeout_seconds,
                    source=summary_source,
                )
            secret = self._resolve_provider_secret(
                database_value=summary.api_key_reference,
                provider_id=summary_provider_id,
                embedding_mode=True,
            )
            if not secret.value:
                raise RuntimeError("Embedding provider secret is unavailable.")
            if not summary.model_id:
                raise RuntimeError("Embedding model is unavailable.")
            return ResolvedEmbeddingConfiguration(
                provider_id=summary_provider_id,
                model_id=summary.model_id,
                api_key=secret.value,
                base_url=summary.base_url or _default_embedding_base_url(summary_provider_id),
                timeout_seconds=summary_timeout_seconds,
                source=summary_source,
            )
        value_json = setting.value_json if setting is not None and isinstance(setting.value_json, dict) else {}
        try:
            provider_id = resolve_string_value(value_json.get("provider_id")) or "disabled"
            model_id = resolve_string_value(value_json.get("model_id"))
            base_url = resolve_string_value(value_json.get("base_url"))
            timeout_value = resolve_float_value(value_json.get("timeout_seconds"))
            timeout_seconds = timeout_value or 30.0
            api_key_value = resolve_string_value(value_json.get("api_key"))
        except ConfigReferenceError as exc:
            raise RuntimeError(str(exc)) from exc
        if provider_id == "disabled":
            return ResolvedEmbeddingConfiguration(
                provider_id="disabled",
                model_id=None,
                api_key=None,
                base_url=None,
                timeout_seconds=timeout_seconds,
                source="database",
            )
        secret = self._resolve_provider_secret(
            database_value=_read_string(value_json.get("api_key")),
            provider_id=provider_id,
            embedding_mode=True,
            database_fallback=api_key_value,
        )
        if not secret.value:
            raise RuntimeError("Embedding provider secret is unavailable.")
        if not model_id:
            raise RuntimeError("Embedding model is unavailable.")
        return ResolvedEmbeddingConfiguration(
            provider_id=provider_id,
            model_id=model_id,
            api_key=secret.value,
            base_url=base_url or _default_embedding_base_url(provider_id),
            timeout_seconds=timeout_seconds,
            source="database",
        )

    def _get_or_migrate_llm_provider_registry_setting(self, settings: Settings) -> AppSetting | None:
        return self._get_setting_model(LLM_PROVIDER_REGISTRY_SETTING_KEY)

    def _read_registry_value_json(self, setting: AppSetting | None) -> dict[str, Any]:
        if setting is not None and isinstance(setting.value_json, dict):
            return setting.value_json
        return {}

    def _resolve_provider_secret(
        self,
        *,
        database_value: str | None,
        provider_id: str,
        embedding_mode: bool = False,
        database_fallback: str | None = None,
    ) -> ResolvedProviderSecret:
        env_reference_name = parse_env_reference(database_value)
        if env_reference_name:
            return ResolvedProviderSecret("environment", env_reference_name, os.environ.get(env_reference_name))
        env_fallback_reference_name = parse_env_reference(database_fallback)
        if env_fallback_reference_name:
            return ResolvedProviderSecret("environment", env_fallback_reference_name, os.environ.get(env_fallback_reference_name))
        if database_value or database_fallback:
            return ResolvedProviderSecret("database", None, database_value or database_fallback)
        return ResolvedProviderSecret("unset", None, None)

    def _get_setting_model(self, setting_key: str) -> AppSetting | None:
        return self.session.execute(
            select(AppSetting).where(AppSetting.setting_key == setting_key).limit(1)
        ).scalar_one_or_none()

    def _upsert_setting(self, setting_key: str, *, value_json: dict[str, object], updated_by_user_id) -> None:
        setting = self._get_setting_model(setting_key)
        if setting is None:
            self.session.add(
                AppSetting(
                    setting_key=setting_key,
                    value_json=value_json,
                    updated_by_user_id=updated_by_user_id,
                )
            )
            return
        setting.value_json = value_json
        setting.updated_by_user_id = updated_by_user_id


def _provider_map(registry: dict[str, Any]) -> dict[str, dict[str, Any]]:
    providers = registry.get("providers")
    if not isinstance(providers, list):
        return {}
    return {
        entry["provider_id"]: entry
        for entry in providers
        if isinstance(entry, dict) and isinstance(entry.get("provider_id"), str)
    }


def _read_setting_updated_at(setting: object | None) -> datetime | None:
    updated_at = getattr(setting, "updated_at", None)
    return updated_at if isinstance(updated_at, datetime) else None


def _normalize_provider_update_record(
    provider: LlmProviderUpdateRecord,
    *,
    existing_provider: dict[str, Any],
    all_model_keys: set[str],
) -> NormalizedProviderUpdateRecord:
    normalized_api_key = _read_string(provider.api_key) or _read_string(existing_provider.get("api_key"))
    normalized_models: list[AllowedModelRecord] = []
    for model in provider.allowed_models:
        normalized_model = _normalize_allowed_model(model, all_model_keys, provider_id=provider.provider_id)
        normalized_models.append(normalized_model)
    resolved_secret = None
    if normalized_api_key:
        env_reference_name = parse_env_reference(normalized_api_key)
        resolved_secret = os.environ.get(env_reference_name) if env_reference_name else normalized_api_key
    return {
        "provider_id": provider.provider_id,
        "enabled": provider.enabled,
        "base_url": _read_string(provider.base_url) or _default_base_url(provider.provider_id),
        "api_key": normalized_api_key,
        "allowed_models": normalized_models,
        "resolved_secret": resolved_secret,
    }


def _normalize_allowed_model(
    model: LlmAllowedModelInput,
    all_model_keys: set[str],
    *,
    provider_id: str,
) -> AllowedModelRecord:
    key = model.key.strip()
    if key in all_model_keys:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Duplicate model key.")
    all_model_keys.add(key)
    return {
        "key": key,
        "model_id": model.model_id.strip(),
        "label": model.label.strip(),
        "openrouter_provider_slug": (
            _read_string(model.openrouter_provider_slug) if provider_id == "openrouter" else None
        ),
        "enabled_for_users": model.enabled_for_users,
        "is_default": False,
        "origin": model.origin,
    }


def _normalize_model_records(value: object, default_model_key: str | None) -> list[AllowedModelRecord]:
    if not isinstance(value, list):
        return []
    normalized: list[AllowedModelRecord] = []
    for entry in value:
        if not isinstance(entry, dict):
            continue
        key = _read_string(entry.get("key"))
        model_id = _read_string(entry.get("model_id"))
        label = _read_string(entry.get("label"))
        if key is None or model_id is None or label is None:
            continue
        normalized.append(
            {
                "key": key,
                "model_id": model_id,
                "label": label,
                "openrouter_provider_slug": _read_string(entry.get("openrouter_provider_slug")),
                "enabled_for_users": bool(entry.get("enabled_for_users")),
                "is_default": key == default_model_key,
                "origin": _read_string(entry.get("origin")) or "custom",
            }
        )
    return normalized


def _list_selectable_models(providers: Sequence[ProviderSummaryRecord]) -> list[SelectableModelRecord]:
    selectable: list[SelectableModelRecord] = []
    for provider in providers:
        if not provider.get("enabled"):
            continue
        allowed_models = provider.get("allowed_models") or []
        for model in allowed_models:
            if not model.get("enabled_for_users"):
                continue
            selectable.append(
                {
                    "key": str(model["key"]),
                    "provider_id": str(provider["provider_id"]),
                    "model_id": str(model["model_id"]),
                    "label": f'{provider_label(str(provider["provider_id"]))} · {model["label"]}',
                    "openrouter_provider_slug": _read_string(model.get("openrouter_provider_slug")),
                    "supports_web_search": supports_provider_web_search(
                        str(provider["provider_id"]),
                        str(model["model_id"]),
                    ),
                }
            )
    return selectable


def _find_provider_for_model(providers: Sequence[ProviderSummaryRecord], model_key: str) -> ProviderSummaryRecord | None:
    for provider in providers:
        for model in provider.get("allowed_models") or []:
            if model.get("key") == model_key:
                return provider
    return None


def _find_runtime_model(providers: Sequence[ProviderSummaryRecord], model_key: str) -> ChatSelectableModel | None:
    for provider in providers:
        if not provider.get("enabled"):
            continue
        provider_id = _read_string(provider.get("provider_id"))
        allowed_models = provider.get("allowed_models")
        if provider_id is None or allowed_models is None:
            continue
        for model in allowed_models:
            if model.get("key") != model_key:
                continue
            model_id = _read_string(model.get("model_id"))
            label = _read_string(model.get("label"))
            if model_id is None or label is None:
                continue
            return ChatSelectableModel(
                key=model_key,
                provider_id=provider_id,
                model_id=model_id,
                label=f"{provider_label(provider_id)} · {label}",
                openrouter_provider_slug=_read_string(model.get("openrouter_provider_slug")),
            )
    return None


def _resolve_default_model_key(
    *,
    providers: Sequence[ProviderSummaryRecord],
    default_model_key: str | None,
) -> str | None:
    if default_model_key is not None:
        matched_provider = _find_provider_for_model(providers, default_model_key)
        if matched_provider is not None and bool(matched_provider.get("enabled")):
            return default_model_key

    for provider in providers:
        if not isinstance(provider, dict) or not provider.get("enabled"):
            continue
        allowed_models = provider.get("allowed_models")
        if not isinstance(allowed_models, list):
            continue
        for model in allowed_models:
            if not isinstance(model, dict):
                continue
            model_key = _read_string(model.get("key"))
            if model_key is not None:
                return model_key
    return None


def _mask_secret(value: str | None) -> str | None:
    if not value:
        return None
    visible_prefix = value[:5]
    return f"{visible_prefix}{'*' * max(len(value) - len(visible_prefix), 3)}"


def _validate_search_language_list(values: list[str], *, field_name: str) -> list[str]:
    normalized: list[str] = []
    seen: set[str] = set()
    for value in values:
        candidate = value.strip().lower()
        if not candidate:
            continue
        if candidate not in SUPPORTED_SEARCH_LANGUAGE_IDS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Unsupported search language in {field_name}.",
            )
        if candidate in seen:
            continue
        seen.add(candidate)
        normalized.append(candidate)
    return normalized


def _default_base_url(provider: str) -> str:
    normalized = provider.strip().lower()
    entry = provider_catalog_entry(normalized)
    default_base_url = entry.get("defaultBaseUrl") if isinstance(entry, dict) else None
    if isinstance(default_base_url, str) and default_base_url.strip():
        return default_base_url.strip()
    return "https://api.openai.com/v1"


def _default_embedding_base_url(provider: str) -> str | None:
    if provider == "disabled":
        return None
    return _default_base_url(provider)
