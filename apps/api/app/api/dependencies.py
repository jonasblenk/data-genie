from __future__ import annotations

from fastapi import Depends
from sqlalchemy.orm import Session

from app.admin_settings.service import AdminSettingsService
from app.admin_users.service import AdminUserService
from app.chat.service import ChatService, get_chat_service
from app.db.session import get_db_session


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
