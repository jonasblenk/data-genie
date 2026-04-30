from __future__ import annotations

from fastapi import Depends
from sqlalchemy.orm import Session

from app.admin_settings.service import AdminSettingsService
from app.admin_users.service import AdminUserService
from app.approvals.service import ApprovalService, get_approval_service
from app.chat.service import ChatService, get_chat_service
from app.connectors.service import ConnectorService, get_connector_service
from app.db.session import get_db_session
from app.retrieval.service import RetrievalService, get_retrieval_service


def connector_service_dependency(
    session: Session = Depends(get_db_session),
) -> ConnectorService:
    return get_connector_service(session)


def approval_service_dependency(
    session: Session = Depends(get_db_session),
) -> ApprovalService:
    return get_approval_service(session)


def admin_user_service_dependency(
    session: Session = Depends(get_db_session),
) -> AdminUserService:
    return AdminUserService(session)


def admin_settings_service_dependency(
    session: Session = Depends(get_db_session),
) -> AdminSettingsService:
    return AdminSettingsService(session)


def chat_service_dependency(
    session: Session = Depends(get_db_session),
) -> ChatService:
    return get_chat_service(session)


def retrieval_service_dependency(
    session: Session = Depends(get_db_session),
) -> RetrievalService:
    return get_retrieval_service(session)
