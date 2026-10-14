from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.api.dependencies import admin_settings_service_dependency
from app.admin_settings.schemas import (
    DiscoverLlmProviderModelsRequest,
    DiscoverLlmProviderModelsSummary,
    LlmSettingsSummary,
    LlmProviderRegistrySummary,
    UpdateLlmSettingsRequest,
    UpdateLlmProviderRegistryRequest,
)
from app.admin_settings.service import AdminSettingsService
from app.auth.service import (
    CurrentActor,
    require_persisted_admin_actor,
    require_persisted_current_actor,
)

router = APIRouter()


@router.get("/llm-providers", response_model=LlmProviderRegistrySummary)
def get_llm_provider_registry(
    _actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: AdminSettingsService = Depends(admin_settings_service_dependency),
) -> LlmProviderRegistrySummary:
    return service.get_llm_provider_registry_summary()


@router.get("/llm", response_model=LlmSettingsSummary)
def get_llm_settings(
    _actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: AdminSettingsService = Depends(admin_settings_service_dependency),
) -> LlmSettingsSummary:
    return service.get_llm_settings_summary()


@router.put("/llm-providers", response_model=LlmProviderRegistrySummary)
def update_llm_provider_registry(
    payload: UpdateLlmProviderRegistryRequest,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: AdminSettingsService = Depends(admin_settings_service_dependency),
) -> LlmProviderRegistrySummary:
    return service.update_llm_provider_registry(
        providers=payload.providers,
        user_model_selection_enabled=payload.user_model_selection_enabled,
        default_model_key=payload.default_model_key,
        actor=actor,
        request_id=request.state.request_id,
    )


@router.post(
    "/llm-providers/{provider_id}/discover-models", response_model=DiscoverLlmProviderModelsSummary
)
def discover_llm_provider_models(
    provider_id: str,
    payload: DiscoverLlmProviderModelsRequest,
    _actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: AdminSettingsService = Depends(admin_settings_service_dependency),
) -> DiscoverLlmProviderModelsSummary:
    return service.discover_llm_provider_models(
        provider_id=provider_id,
        base_url=payload.base_url,
        api_key=payload.api_key,
    )


@router.put("/llm", response_model=LlmSettingsSummary)
def update_llm_settings(
    payload: UpdateLlmSettingsRequest,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_admin_actor),
    service: AdminSettingsService = Depends(admin_settings_service_dependency),
) -> LlmSettingsSummary:
    return service.update_llm_settings(
        provider=payload.provider,
        model=payload.model,
        api_key=payload.api_key,
        actor=actor,
        request_id=request.state.request_id,
    )
