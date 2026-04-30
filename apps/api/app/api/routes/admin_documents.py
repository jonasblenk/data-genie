from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import asc, desc, func, select
from sqlalchemy.orm import Session

from app.auth.service import CurrentActor, require_persisted_admin_actor
from app.db.models import Connector, DocumentChunk, SourceDocument
from app.db.session import get_db_session
from data_genie_plugin_base.api_runtime import get_plugin_registry

router = APIRouter()


class AdminDocumentRecord(BaseModel):
    model_config = ConfigDict(from_attributes=False)

    id: UUID
    connector_id: UUID
    connector_type: str
    plugin_id: str | None = None
    plugin_label: str | None = None
    connector_name: str
    external_id: str
    title: str
    source_url: str | None
    mime_type: str | None
    status: str
    embedding_model: str | None
    chunk_count: int
    allowed_principal_ids: list[str]
    metadata_json: dict
    last_indexed_at: datetime | None
    source_updated_at: datetime | None
    created_at: datetime


class AdminDocumentPage(BaseModel):
    items: list[AdminDocumentRecord]
    total: int
    page: int
    page_size: int


SortField = Literal["title", "last_indexed_at", "source_updated_at", "created_at", "chunk_count"]

_SORT_COLUMNS = {
    "title": SourceDocument.title,
    "last_indexed_at": SourceDocument.last_indexed_at,
    "source_updated_at": SourceDocument.source_updated_at,
    "created_at": SourceDocument.created_at,
}


@router.get("", response_model=AdminDocumentPage)
def list_admin_documents(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    connector_id: UUID | None = Query(None),
    search: str | None = Query(None),
    sort_by: SortField = Query("last_indexed_at"),
    sort_dir: Literal["asc", "desc"] = Query("desc"),
    _actor: CurrentActor = Depends(require_persisted_admin_actor),
    session: Session = Depends(get_db_session),
) -> AdminDocumentPage:
    embedding_model_sq = (
        select(DocumentChunk.embedding_model)
        .where(DocumentChunk.document_id == SourceDocument.id)
        .where(DocumentChunk.embedding_model.is_not(None))
        .order_by(DocumentChunk.created_at.desc())
        .limit(1)
        .correlate(SourceDocument)
        .scalar_subquery()
    )

    chunk_count_sq = (
        select(func.count(DocumentChunk.id))
        .where(DocumentChunk.document_id == SourceDocument.id)
        .correlate(SourceDocument)
        .scalar_subquery()
    )

    acl_sq = (
        select(DocumentChunk.allowed_principal_ids)
        .where(DocumentChunk.document_id == SourceDocument.id)
        .order_by(DocumentChunk.created_at.asc())
        .limit(1)
        .correlate(SourceDocument)
        .scalar_subquery()
    )

    base_query = (
        select(
            SourceDocument.id,
            SourceDocument.connector_id,
            Connector.connector_type.label("connector_type"),
            Connector.name.label("connector_name"),
            SourceDocument.external_id,
            SourceDocument.title,
            SourceDocument.source_url,
            SourceDocument.mime_type,
            SourceDocument.status,
            embedding_model_sq.label("embedding_model"),
            chunk_count_sq.label("chunk_count"),
            acl_sq.label("allowed_principal_ids"),
            SourceDocument.metadata_json,
            SourceDocument.last_indexed_at,
            SourceDocument.source_updated_at,
            SourceDocument.created_at,
        )
        .join(Connector, Connector.id == SourceDocument.connector_id)
    )

    if connector_id is not None:
        base_query = base_query.where(SourceDocument.connector_id == connector_id)
    if search:
        base_query = base_query.where(SourceDocument.title.ilike(f"%{search}%"))

    count_query = select(func.count()).select_from(base_query.subquery())
    total: int = session.execute(count_query).scalar_one()

    offset = (page - 1) * page_size
    sort_col = _SORT_COLUMNS.get(sort_by, SourceDocument.last_indexed_at)
    order_expr = desc(sort_col).nulls_last() if sort_dir == "desc" else asc(sort_col).nulls_last()
    # chunk_count is a subquery label — sort by expression directly
    if sort_by == "chunk_count":
        order_expr = desc(chunk_count_sq) if sort_dir == "desc" else asc(chunk_count_sq)
    rows = session.execute(
        base_query
        .order_by(order_expr)
        .offset(offset)
        .limit(page_size)
    ).all()

    items = [
        AdminDocumentRecord(
            id=row.id,
            connector_id=row.connector_id,
            connector_type=str(row.connector_type if hasattr(row.connector_type, "value") else row.connector_type),
            plugin_id=plugin_metadata.plugin_id if plugin_metadata is not None else None,
            plugin_label=plugin_metadata.label if plugin_metadata is not None else None,
            connector_name=row.connector_name,
            external_id=row.external_id,
            title=row.title,
            source_url=row.source_url,
            mime_type=row.mime_type,
            status=str(row.status.value if hasattr(row.status, "value") else row.status),
            embedding_model=row.embedding_model,
            chunk_count=row.chunk_count,
            allowed_principal_ids=list(row.allowed_principal_ids) if row.allowed_principal_ids else [],
            metadata_json=row.metadata_json or {},
            last_indexed_at=row.last_indexed_at,
            source_updated_at=row.source_updated_at,
            created_at=row.created_at,
        )
        for row in rows
        for plugin_metadata in [
            _resolve_plugin_metadata(str(row.connector_type if hasattr(row.connector_type, "value") else row.connector_type))
        ]
    ]

    return AdminDocumentPage(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )


def _resolve_plugin_metadata(connector_type: str):
    try:
        return get_plugin_registry().get_by_connector_type(connector_type).metadata
    except KeyError:
        return None
