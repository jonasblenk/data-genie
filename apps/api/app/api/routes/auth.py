from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.api.dependencies import connector_service_dependency
from app.auth.google_sso import exchange_google_authorization_code
from app.auth.oidc import OidcTokenVerifier
from app.auth.schemas import (
    GoogleSsoCodeExchangeRequest,
    GoogleSsoCodeExchangeResponse,
    SessionInfo,
)
from app.auth.session_cookie import GoogleSsoSession, clear_auth_session_cookie, dump_google_sso_session
from app.auth.service import (
    build_session_payload,
    CurrentActor,
    require_persisted_current_actor,
    resolve_persisted_actor,
)
from app.config import get_settings
from app.connectors.schemas import PluginActorIdentitySummary
from app.connectors.service import ConnectorService
from app.db.session import get_db_session

router = APIRouter()


@router.get("/session", response_model=SessionInfo)
def get_session(
    request: Request,
    actor=Depends(resolve_persisted_actor),
    _session: Session = Depends(get_db_session),
) -> SessionInfo:
    return SessionInfo.model_validate(build_session_payload(request, actor))


@router.get("/me", response_model=SessionInfo)
def get_current_user_session(
    request: Request,
    actor=Depends(require_persisted_current_actor),
    _session: Session = Depends(get_db_session),
) -> SessionInfo:
    return SessionInfo.model_validate(build_session_payload(request, actor))


@router.post("/plugins/{plugin_id}/connectors/{connector_id}/identity/sync", response_model=PluginActorIdentitySummary)
def sync_connector_plugin_identity(
    plugin_id: str,
    connector_id: UUID,
    request: Request,
    actor: CurrentActor = Depends(require_persisted_current_actor),
    service: ConnectorService = Depends(connector_service_dependency),
) -> PluginActorIdentitySummary:
    identity = service.sync_connector_plugin_identity(
        plugin_id=plugin_id,
        connector_id=connector_id,
        actor=actor,
        request_id=request.state.request_id,
    )
    return PluginActorIdentitySummary.model_validate(identity)


@router.post("/google/exchange", response_model=GoogleSsoCodeExchangeResponse)
def exchange_google_code(
    response: Response,
    payload: GoogleSsoCodeExchangeRequest,
) -> GoogleSsoCodeExchangeResponse:
    settings = get_settings()
    token_bundle = exchange_google_authorization_code(
        settings=settings,
        code=payload.code,
        code_verifier=payload.code_verifier,
        redirect_uri=payload.redirect_uri,
    )
    if token_bundle.id_token is None:
        raise RuntimeError("Google SSO exchange did not return an ID token.")
    verified_token = OidcTokenVerifier(settings).verify_token(token_bundle.id_token)
    cookie_value = dump_google_sso_session(
        GoogleSsoSession(
            subject=verified_token.subject,
            email=verified_token.email,
            display_name=verified_token.display_name,
            profile_image_url=verified_token.profile_image_url,
            group_ids=verified_token.group_ids,
            refresh_token=token_bundle.refresh_token,
            access_token_expires_at=token_bundle.access_token_expires_at,
        ),
        settings=settings,
    )
    response.set_cookie(
        key=settings.auth_session_cookie_name,
        value=cookie_value,
        max_age=settings.auth_session_cookie_max_age_seconds,
        httponly=True,
        samesite="lax",
        secure=settings.app_env != "development",
        path="/",
    )
    return GoogleSsoCodeExchangeResponse()


@router.post("/logout", status_code=204)
def logout(response: Response) -> Response:
    response.status_code = 204
    clear_auth_session_cookie(response, get_settings())
    return response
