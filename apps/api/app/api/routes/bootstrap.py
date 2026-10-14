from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from app.admin_settings.service import AdminSettingsService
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


@router.get("", response_model=BootstrapStatus)
def get_bootstrap_status(
    session: Session = Depends(get_db_session),
) -> BootstrapStatus:
    settings = get_settings()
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
    )
