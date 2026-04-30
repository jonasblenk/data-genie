from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field
from app.common.schemas import CompatBaseModel as BaseModel

from data_genie_plugin_base import ConnectorType


class ChatSessionCreateRequest(BaseModel):
    pseudo_id: str | None = Field(default=None, min_length=2, max_length=2)
    message: str = Field(default="", max_length=4000)
    chat_mode: str = Field(default="grounded")
    connector_types: list[ConnectorType] = Field(default_factory=list)
    model_key: str | None = Field(default=None, max_length=128)


class ChatSessionUpdateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    message: str | None = Field(default=None, max_length=4000)
    chat_mode: str | None = Field(default=None)
    connector_types: list[ConnectorType] | None = Field(default=None)
    model_key: str | None = Field(default=None, max_length=128)


class ChatSessionRecord(BaseModel):
    id: str
    pseudo_id: str
    title: str | None
    message: str
    chat_mode: str
    connector_types: list[ConnectorType]
    selected_model_key: str | None = None
    approval_id: str | None = None
    created_at: datetime
    updated_at: datetime


class ChatSessionPageRecord(BaseModel):
    items: list[ChatSessionRecord] = Field(default_factory=list)
    next_cursor: str | None = None
    has_more: bool = False


class ChatCitation(BaseModel):
    kind: Literal["retrieval", "web"] = "retrieval"
    document_id: str | UUID | None = None
    chunk_id: str | UUID | None = None
    connector_type: str = "web"
    plugin_id: str | None = None
    plugin_label: str | None = None
    title: str
    source_url: str | None = None
    citation_text: str | None = None
    path: str | None = None
    snippet: str
    score: int | None = None


class ChatToolCall(BaseModel):
    id: str | None = None
    phase: str | None = None
    tool_name: str
    connector_type: str
    tool_kind: str | None = None
    plugin_id: str | None = None
    plugin_label: str | None = None
    llm_initiated: bool = False
    arguments: dict[str, object] = Field(default_factory=dict)
    result: dict[str, object] | None = None
    result_summary: str | None = None
    search_results: list[dict[str, object]] = Field(default_factory=list)
    document_id: str | UUID | None = None
    title: str | None = None
    source_url: str | None = None
    status: str
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error: str | None = None


class ChatSessionMessageRecord(BaseModel):
    id: str
    role: str
    content: str
    citations: list[ChatCitation]
    tool_calls: list[ChatToolCall] = Field(default_factory=list)
    generation_provider: str | None = None
    generation_model: str | None = None
    generation_usage: dict[str, int] | None = None
    response_duration_seconds: float | None = None
    created_at: datetime


class ChatSessionDetailRecord(ChatSessionRecord):
    messages: list[ChatSessionMessageRecord]


class ChatQueryRequest(BaseModel):
    session_id: str | None = None
    message: str = Field(min_length=2, max_length=4000)
    chat_mode: str = Field(default="grounded")
    connector_types: list[ConnectorType] = Field(default_factory=list)
    search_languages: list[str] = Field(default_factory=list, max_length=16)
    lexical_enabled: bool = False
    web_search_enabled: bool = False
    max_citations: int = Field(default=10, ge=1, le=16)
    model_key: str | None = Field(default=None, max_length=128)


class ChatQueryResponse(BaseModel):
    session_id: str | None = None
    selected_model_key: str | None = None
    message: str
    answer: str
    answer_mode: str
    generation_provider: str | None = None
    generation_model: str | None = None
    generation_usage: dict[str, int] | None = None
    generation_error: str | None = None
    llm_debug: dict[str, object] | None = None
    response_duration_seconds: float | None = None
    citations: list[ChatCitation]
    tool_calls: list[ChatToolCall] = Field(default_factory=list)


class ChatStreamEvent(BaseModel):
    event: str
    data: dict[str, object] = Field(default_factory=dict)


class ChatSelectableModelRecord(BaseModel):
    key: str
    provider_id: str
    label: str
    model_id: str
    supports_web_search: bool = False


class ChatSettingsRecord(BaseModel):
    user_model_selection_enabled: bool = False
    default_model_key: str | None = None
    available_models: list[ChatSelectableModelRecord] = Field(default_factory=list)
    general_web_search_supported: bool = False
