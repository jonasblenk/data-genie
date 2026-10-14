from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field
from app.common.schemas import CompatBaseModel as BaseModel

ManagedProviderId = Literal["openai", "anthropic", "openrouter", "gemini", "mistral"]
ModelOrigin = Literal["catalog", "custom"]


class LlmAllowedModelRecord(BaseModel):
    key: str = Field(min_length=1, max_length=128)
    model_id: str = Field(min_length=1, max_length=128)
    label: str = Field(min_length=1, max_length=128)
    openrouter_provider_slug: str | None = Field(default=None, max_length=128)
    enabled_for_users: bool = True
    is_default: bool = False
    origin: ModelOrigin = "custom"


class LlmProviderAdminRecord(BaseModel):
    provider_id: ManagedProviderId
    enabled: bool = False
    runtime_supported: bool = False
    display_name: str
    base_url: str | None = None
    api_key_reference: str | None = None
    has_secret: bool = False
    masked_secret: str | None = None
    allowed_models: list[LlmAllowedModelRecord] = Field(default_factory=list)
    updated_at: datetime | None = None


class LlmProviderRegistrySummary(BaseModel):
    providers: list[LlmProviderAdminRecord] = Field(default_factory=list)
    user_model_selection_enabled: bool = False
    default_model_key: str | None = None


class LlmAllowedModelInput(BaseModel):
    key: str = Field(min_length=1, max_length=128)
    model_id: str = Field(min_length=1, max_length=128)
    label: str = Field(min_length=1, max_length=128)
    openrouter_provider_slug: str | None = Field(default=None, max_length=128)
    enabled_for_users: bool = True
    origin: ModelOrigin = "custom"


class LlmProviderUpdateRecord(BaseModel):
    provider_id: ManagedProviderId
    enabled: bool = False
    base_url: str | None = Field(default=None, max_length=512)
    api_key: str | None = Field(default=None, min_length=1, max_length=512)
    allowed_models: list[LlmAllowedModelInput] = Field(default_factory=list, max_length=32)


class UpdateLlmProviderRegistryRequest(BaseModel):
    providers: list[LlmProviderUpdateRecord] = Field(
        default_factory=list, min_length=1, max_length=5
    )
    user_model_selection_enabled: bool = False
    default_model_key: str | None = Field(default=None, max_length=128)


class DiscoverLlmProviderModelsRequest(BaseModel):
    base_url: str | None = Field(default=None, max_length=512)
    api_key: str | None = Field(default=None, min_length=1, max_length=512)


class DiscoveredLlmModelRecord(BaseModel):
    key: str = Field(min_length=1, max_length=128)
    model_id: str = Field(min_length=1, max_length=128)
    label: str = Field(min_length=1, max_length=128)
    released_at: datetime | None = None
    origin: ModelOrigin = "custom"


class DiscoverLlmProviderModelsSummary(BaseModel):
    provider_id: ManagedProviderId
    models: list[DiscoveredLlmModelRecord] = Field(default_factory=list)


class LlmSettingsSummary(BaseModel):
    provider: str
    model: str | None = None
    has_api_key: bool = False
    masked_api_key: str | None = None
    source: str
    updated_at: datetime | None = None
    provider_supported: bool = False


class UpdateLlmSettingsRequest(BaseModel):
    provider: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=128)
    api_key: str | None = Field(default=None, min_length=1, max_length=512)
