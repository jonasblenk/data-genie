from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from app.admin_settings.service import AdminSettingsService
from app.chat.search_languages import resolve_search_language_settings
from app.config import get_settings
from app.db.session import get_db_session
from typing import cast

router = APIRouter()


class BootstrapStatus(BaseModel):
    app_name: str
    environment: str
    auth_mode: str
    database_configured: bool
    oidc_ready: bool
    available_search_languages: list[str]
    default_search_languages: list[str]


@router.get("", response_model=BootstrapStatus)
def get_bootstrap_status(
    session: Session = Depends(get_db_session),
) -> BootstrapStatus:
    settings = get_settings()
    try:
        search_language_settings = AdminSettingsService(session).get_search_language_settings_summary()
    except (OperationalError, ProgrammingError):
        available_search_languages, default_search_languages = resolve_search_language_settings(
            available_search_languages=None,
            default_search_languages=None,
        )
        search_language_settings = {
            "available_search_languages": list(available_search_languages),
            "default_search_languages": list(default_search_languages),
        }
    oidc_ready = bool(
        settings.oidc_issuer_url
        and settings.oidc_client_id
        and (settings.oidc_shared_secret or settings.oidc_jwks_url)
    )
    google_sso_ready = bool(
        (settings.google_sso_client_id or settings.oidc_client_id)
        and settings.google_sso_client_secret
    )
    return BootstrapStatus(
        app_name=settings.app_name,
        environment=settings.app_env,
        auth_mode=settings.auth_mode,
        database_configured=settings.database_url.startswith("postgresql+psycopg://"),
        oidc_ready=google_sso_ready if settings.auth_mode == "google_sso" else oidc_ready,
        available_search_languages=cast(list[str], search_language_settings["available_search_languages"]),
        default_search_languages=cast(list[str], search_language_settings["default_search_languages"]),
    )
