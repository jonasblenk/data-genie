from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.models import IdentityProvider, Principal, PrincipalType, User, UserPrincipal
from app.db.session import get_db_session
from app.auth.google_sso import refresh_google_authorization
from app.auth.oidc import OidcTokenVerifier, OidcVerificationError, VerifiedOidcToken
from app.auth.session_cookie import (
    GoogleSsoSession,
    load_google_sso_session,
    stage_google_sso_session_cookie,
)
from app.auth.actor import CurrentActor


@dataclass(frozen=True, slots=True)
class PrincipalMembership:
    principal_type: PrincipalType
    external_id: str
    display_name: str


def build_provider_config(settings: Settings) -> dict[str, str | None]:
    return {
        "mode": settings.auth_mode,
        "issuer_url": _resolve_sso_issuer_url(settings),
        "client_id": _resolve_sso_client_id(settings),
        "audience": _resolve_sso_audience(settings),
        "hosted_domain": settings.google_sso_hosted_domain
        if settings.auth_mode == "google_sso"
        else None,
    }


def resolve_current_actor(
    request: Request,
    authorization: str | None = Header(default=None),
    x_data_genie_user: str | None = Header(default=None),
    x_data_genie_name: str | None = Header(default=None),
    x_data_genie_admin: str | None = Header(default=None),
    x_data_genie_auditor: str | None = Header(default=None),
    x_data_genie_principals: str | None = Header(default=None),
) -> CurrentActor | None:
    if getattr(request.state, "actor_resolved", False):
        return getattr(request.state, "actor", None)

    settings = get_settings()

    if settings.auth_mode == "development":
        return _resolve_development_actor(
            request=request,
            settings=settings,
            x_data_genie_user=x_data_genie_user,
            x_data_genie_name=x_data_genie_name,
            x_data_genie_admin=x_data_genie_admin,
            x_data_genie_auditor=x_data_genie_auditor,
            x_data_genie_principals=x_data_genie_principals,
        )

    if settings.auth_mode in {"oidc", "google_sso"}:
        verifier = OidcTokenVerifier(settings)
        verified_token: VerifiedOidcToken | None = None
        if authorization:
            try:
                verified_token = verifier.verify_bearer_token(authorization)
            except OidcVerificationError as exc:
                request.state.actor = None
                request.state.actor_auth_error = str(exc)
                request.state.actor_auth_error_code = exc.code
                request.state.actor_resolved = True
                return None
        elif settings.auth_mode == "google_sso":
            session_cookie = load_google_sso_session(request, settings)
            if session_cookie is not None:
                try:
                    session_cookie, verified_token = _resolve_google_sso_session_actor(
                        request=request,
                        settings=settings,
                        verifier=verifier,
                        session_cookie=session_cookie,
                    )
                except HTTPException as exc:
                    request.state.clear_auth_session_cookie = True
                    request.state.actor = None
                    request.state.actor_auth_error = exc.detail
                    request.state.actor_auth_error_code = "token_invalid"
                    request.state.actor_resolved = True
                    return None
                except OidcVerificationError as exc:
                    request.state.clear_auth_session_cookie = True
                    request.state.actor = None
                    request.state.actor_auth_error = str(exc)
                    request.state.actor_auth_error_code = exc.code
                    request.state.actor_resolved = True
                    return None

        if verified_token is None:
            if settings.app_env == "development":
                return _resolve_development_actor(
                    request=request,
                    settings=settings,
                    x_data_genie_user=x_data_genie_user,
                    x_data_genie_name=x_data_genie_name,
                    x_data_genie_admin=x_data_genie_admin,
                    x_data_genie_auditor=x_data_genie_auditor,
                    x_data_genie_principals=x_data_genie_principals,
                )
            request.state.actor = None
            request.state.actor_auth_error = None
            request.state.actor_auth_error_code = None
            request.state.actor_resolved = True
            return None

        normalized_group_ids = [f"group:{group_id}" for group_id in verified_token.group_ids]
        normalized_principal_ids = normalize_principal_ids(
            verified_token.email,
            normalized_group_ids,
        )
        admin_group_ids = {f"group:{group_id}" for group_id in settings.oidc_admin_group_ids}
        auditor_group_ids = {f"group:{group_id}" for group_id in settings.oidc_auditor_group_ids}
        actor = CurrentActor(
            email=verified_token.email,
            display_name=verified_token.display_name,
            identity_provider=settings.oidc_identity_provider,
            is_admin=bool(admin_group_ids.intersection(normalized_principal_ids)),
            is_auditor=bool(auditor_group_ids.intersection(normalized_principal_ids)),
            principal_ids=normalized_principal_ids,
            external_subject=verified_token.subject,
            token_expires_at=_read_token_expiration(getattr(verified_token, "claims", {})),
            profile_image_url=getattr(verified_token, "profile_image_url", None),
        )
        request.state.actor = actor
        request.state.actor_auth_error = None
        request.state.actor_auth_error_code = None
        request.state.actor_resolved = True
        return actor

    request.state.actor = None
    request.state.actor_auth_error = None
    request.state.actor_auth_error_code = None
    request.state.actor_resolved = True
    return None


def _resolve_google_sso_session_actor(
    *,
    request: Request,
    settings: Settings,
    verifier: OidcTokenVerifier,
    session_cookie: GoogleSsoSession,
) -> tuple[GoogleSsoSession, VerifiedOidcToken]:
    if session_cookie.access_token_expires_at <= datetime.now(tz=UTC):
        refreshed = refresh_google_authorization(
            settings=settings,
            refresh_token=session_cookie.refresh_token,
        )
        if refreshed.id_token:
            verified_token = verifier.verify_token(refreshed.id_token)
            session_cookie = GoogleSsoSession(
                subject=verified_token.subject,
                email=verified_token.email,
                display_name=verified_token.display_name,
                profile_image_url=verified_token.profile_image_url,
                group_ids=verified_token.group_ids,
                refresh_token=refreshed.refresh_token,
                access_token_expires_at=refreshed.access_token_expires_at,
            )
        else:
            verified_token = VerifiedOidcToken(
                subject=session_cookie.subject,
                email=session_cookie.email,
                display_name=session_cookie.display_name,
                profile_image_url=session_cookie.profile_image_url,
                group_ids=session_cookie.group_ids,
                claims={"exp": int(refreshed.access_token_expires_at.timestamp())},
            )
            session_cookie = GoogleSsoSession(
                subject=session_cookie.subject,
                email=session_cookie.email,
                display_name=session_cookie.display_name,
                profile_image_url=session_cookie.profile_image_url,
                group_ids=session_cookie.group_ids,
                refresh_token=refreshed.refresh_token,
                access_token_expires_at=refreshed.access_token_expires_at,
            )
        stage_google_sso_session_cookie(request, session_cookie)
        return session_cookie, verified_token

    return session_cookie, VerifiedOidcToken(
        subject=session_cookie.subject,
        email=session_cookie.email,
        display_name=session_cookie.display_name,
        profile_image_url=session_cookie.profile_image_url,
        group_ids=session_cookie.group_ids,
        claims={"exp": int(session_cookie.access_token_expires_at.timestamp())},
    )


def _resolve_development_actor(
    *,
    request: Request,
    settings: Settings,
    x_data_genie_user: str | None,
    x_data_genie_name: str | None,
    x_data_genie_admin: str | None,
    x_data_genie_auditor: str | None,
    x_data_genie_principals: str | None,
) -> CurrentActor | None:
    configured_dev_user = (settings.dev_user_email or "").strip()
    resolved_dev_user = x_data_genie_user if x_data_genie_user is not None else configured_dev_user

    if not resolved_dev_user:
        request.state.actor = None
        request.state.actor_auth_error = None
        request.state.actor_auth_error_code = None
        request.state.actor_resolved = True
        return None

    email = resolved_dev_user.strip()
    if not email:
        request.state.actor = None
        request.state.actor_auth_error = None
        request.state.actor_auth_error_code = None
        request.state.actor_resolved = True
        return None

    principal_ids = normalize_principal_ids(
        email,
        (x_data_genie_principals or resolved_dev_user).split(","),
    )
    actor = CurrentActor(
        email=email,
        display_name=x_data_genie_name or email.split("@")[0].replace(".", " ").title(),
        identity_provider="development",
        is_admin=(x_data_genie_admin or "").lower() == "true",
        is_auditor=(x_data_genie_auditor or "").lower() == "true",
        principal_ids=principal_ids,
        external_subject=email,
    )
    request.state.actor = actor
    request.state.actor_auth_error = None
    request.state.actor_auth_error_code = None
    request.state.actor_resolved = True
    return actor


def build_principal_memberships(actor: CurrentActor) -> tuple[PrincipalMembership, ...]:
    memberships: list[PrincipalMembership] = []

    for normalized_id in normalize_principal_ids(actor.email, actor.principal_ids):
        memberships.append(
            PrincipalMembership(
                principal_type=_resolve_principal_type(normalized_id),
                external_id=normalized_id,
                display_name=_build_principal_display_name(normalized_id, actor),
            )
        )

    return tuple(memberships)


def ensure_actor_persisted(session: Session, actor: CurrentActor) -> CurrentActor:
    if actor.user_id is not None:
        return actor

    provider = IdentityProvider(actor.identity_provider)
    external_subject = (actor.external_subject or actor.email).strip()
    now = datetime.now(tz=UTC)
    requested_is_admin = actor.is_admin
    requested_is_auditor = actor.is_auditor
    user = session.execute(
        select(User).where(
            User.identity_provider == provider,
            User.external_subject == external_subject,
        )
    ).scalar_one_or_none()

    if user is None:
        # Preserve the existing user row when older local/dev identities already own the email.
        user = session.execute(select(User).where(User.email == actor.email)).scalar_one_or_none()

    if user is None:
        admin_count = session.execute(
            select(func.count()).select_from(User).where(User.is_admin == True)  # noqa: E712
        ).scalar_one()
        is_first_user = admin_count == 0
        user = User(
            email=actor.email,
            display_name=actor.display_name,
            profile_image_url=actor.profile_image_url,
            identity_provider=provider,
            external_subject=external_subject,
            is_active=True,
            is_admin=actor.is_admin or is_first_user,
            is_auditor=actor.is_auditor,
            last_login_at=now,
        )
        session.add(user)
        session.flush()
    else:
        resolved_display_name = _resolve_user_display_name(
            current_display_name=user.display_name,
            requested_display_name=actor.display_name,
            email=actor.email,
        )
        user.email = actor.email
        user.display_name = resolved_display_name
        user.profile_image_url = actor.profile_image_url or user.profile_image_url
        user.identity_provider = provider
        user.external_subject = external_subject
        user.is_active = True
        user.last_login_at = now

    actor.display_name = user.display_name
    actor.profile_image_url = user.profile_image_url
    memberships = build_principal_memberships(actor)
    principals = _upsert_principals(session=session, provider=provider, memberships=memberships)
    _replace_user_principal_memberships(session=session, user_id=user.id, principals=principals)
    actor.user_id = user.id
    actor.is_admin = user.is_admin or requested_is_admin
    actor.is_auditor = user.is_auditor or requested_is_auditor
    return actor


def resolve_persisted_actor(
    request: Request,
    session: Session = Depends(get_db_session),
    actor: CurrentActor | None = Depends(resolve_current_actor),
) -> CurrentActor | None:
    if actor is None:
        _raise_for_actor_auth_error(request)
        return None
    return _resolve_request_persisted_actor(request=request, session=session, actor=actor)


def require_current_actor(
    request: Request,
    authorization: str | None = Header(default=None),
    x_data_genie_user: str | None = Header(default=None),
    x_data_genie_name: str | None = Header(default=None),
    x_data_genie_admin: str | None = Header(default=None),
    x_data_genie_auditor: str | None = Header(default=None),
    x_data_genie_principals: str | None = Header(default=None),
) -> CurrentActor:
    actor = resolve_current_actor(
        request=request,
        authorization=authorization,
        x_data_genie_user=x_data_genie_user,
        x_data_genie_name=x_data_genie_name,
        x_data_genie_admin=x_data_genie_admin,
        x_data_genie_auditor=x_data_genie_auditor,
        x_data_genie_principals=x_data_genie_principals,
    )
    _raise_for_actor_auth_error(request)
    if actor is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication is required for this endpoint.",
        )
    return actor


def require_persisted_current_actor(
    request: Request,
    session: Session = Depends(get_db_session),
    actor: CurrentActor = Depends(require_current_actor),
) -> CurrentActor:
    return _resolve_request_persisted_actor(request=request, session=session, actor=actor)


def require_persisted_admin_actor(
    request: Request,
    session: Session = Depends(get_db_session),
    actor: CurrentActor = Depends(require_current_actor),
) -> CurrentActor:
    persisted_actor = _resolve_request_persisted_actor(
        request=request, session=session, actor=actor
    )
    if not persisted_actor.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges are required for this endpoint.",
        )
    return persisted_actor


def build_session_payload(request: Request, actor: CurrentActor | None) -> dict[str, object]:
    settings = get_settings()
    provider = build_provider_config(settings)
    normalized_principal_ids = (
        [] if actor is None else normalize_principal_ids(actor.email, actor.principal_ids)
    )

    return {
        "authenticated": actor is not None,
        "request_id": request.state.request_id,
        "auth_mode": settings.auth_mode,
        "provider": provider,
        "user": None
        if actor is None
        else {
            "email": actor.email,
            "display_name": actor.display_name,
            "profile_image_url": actor.profile_image_url,
            "identity_provider": actor.identity_provider,
            "is_admin": actor.is_admin,
            "is_auditor": actor.is_auditor,
            "principal_ids": normalized_principal_ids,
        },
        "token_expires_at": None if actor is None else actor.token_expires_at,
        "issued_at": datetime.now(tz=UTC),
    }


def _resolve_sso_client_id(settings: Settings) -> str | None:
    if settings.auth_mode == "google_sso":
        return settings.google_sso_client_id or settings.oidc_client_id
    return settings.oidc_client_id


def _resolve_sso_issuer_url(settings: Settings) -> str | None:
    if settings.auth_mode == "google_sso":
        return "https://accounts.google.com"
    return settings.oidc_issuer_url


def _resolve_sso_audience(settings: Settings) -> str | None:
    if settings.auth_mode == "google_sso":
        return settings.oidc_audience or _resolve_sso_client_id(settings)
    return settings.oidc_audience


def _raise_for_actor_auth_error(request: Request) -> None:
    detail = getattr(request.state, "actor_auth_error", None)
    error_code = getattr(request.state, "actor_auth_error_code", None)
    if isinstance(detail, str) and detail.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=detail,
            headers={}
            if not isinstance(error_code, str) or not error_code.strip()
            else {"X-Data-Genie-Auth-Error-Code": error_code.strip()},
        )


def build_user_principal_id(email: str) -> str:
    return f"user:{email.strip()}"


def build_domain_principal_id(email: str) -> str:
    normalized_email = email.strip()
    if "@" not in normalized_email:
        return ""
    domain = normalized_email.rsplit("@", 1)[1].strip().lower()
    if not domain:
        return ""
    return f"group:domain:{domain}"


def normalize_principal_id(principal_id: str) -> str:
    normalized_id = principal_id.strip()
    if not normalized_id:
        return ""
    if normalized_id.startswith("group:"):
        return normalized_id
    if normalized_id.startswith("user:"):
        user_id = normalized_id.removeprefix("user:").strip()
        return "" if not user_id else f"user:{user_id}"
    return build_user_principal_id(normalized_id)


def normalize_principal_ids(
    actor_email: str, principal_ids: list[str] | tuple[str, ...]
) -> list[str]:
    normalized_principal_ids: list[str] = []
    seen: set[str] = set()

    for principal_id in [actor_email, *principal_ids]:
        normalized_id = normalize_principal_id(principal_id)
        if not normalized_id or normalized_id in seen:
            continue

        seen.add(normalized_id)
        normalized_principal_ids.append(normalized_id)

    domain_principal_id = build_domain_principal_id(actor_email)
    if domain_principal_id and domain_principal_id not in seen:
        normalized_principal_ids.append(domain_principal_id)

    return normalized_principal_ids


def _resolve_principal_type(principal_id: str) -> PrincipalType:
    if principal_id.startswith("group:"):
        return PrincipalType.GROUP
    return PrincipalType.USER


def _build_principal_display_name(principal_id: str, actor: CurrentActor) -> str:
    if principal_id == build_user_principal_id(actor.email):
        return actor.display_name
    if principal_id.startswith("group:"):
        return principal_id.removeprefix("group:").replace("-", " ").replace("_", " ").title()
    return principal_id.removeprefix("user:")


def _resolve_user_display_name(
    *, current_display_name: str, requested_display_name: str, email: str
) -> str:
    normalized_requested = requested_display_name.strip()
    if normalized_requested and normalized_requested.casefold() != email.strip().casefold():
        return normalized_requested

    normalized_current = current_display_name.strip()
    if normalized_current:
        return normalized_current

    return normalized_requested or email.strip()


def _upsert_principals(
    *,
    session: Session,
    provider: IdentityProvider,
    memberships: tuple[PrincipalMembership, ...],
) -> list[Principal]:
    if not memberships:
        return []

    external_ids = [membership.external_id for membership in memberships]
    principals_by_external_id = {
        principal.external_id: principal
        for principal in session.execute(
            select(Principal).where(
                Principal.provider == provider,
                Principal.external_id.in_(external_ids),
            )
        ).scalars()
    }

    principals: list[Principal] = []
    for membership in memberships:
        principal = principals_by_external_id.get(membership.external_id)
        if principal is None:
            try:
                with session.begin_nested():
                    principal = Principal(
                        principal_type=membership.principal_type,
                        provider=provider,
                        external_id=membership.external_id,
                        display_name=membership.display_name,
                    )
                    session.add(principal)
                    session.flush()
            except IntegrityError:
                principal = session.execute(
                    select(Principal).where(
                        Principal.provider == provider,
                        Principal.external_id == membership.external_id,
                    )
                ).scalar_one()
            principals_by_external_id[membership.external_id] = principal
        else:
            principal.principal_type = membership.principal_type
            principal.display_name = membership.display_name
        principals.append(principal)

    return principals


def _replace_user_principal_memberships(
    *,
    session: Session,
    user_id: UUID,
    principals: list[Principal],
) -> None:
    desired_principal_ids = {principal.id for principal in principals}
    existing_principal_ids = set(
        session.execute(
            select(UserPrincipal.principal_id).where(UserPrincipal.user_id == user_id)
        ).scalars()
    )

    stale_principal_ids = existing_principal_ids - desired_principal_ids
    if stale_principal_ids:
        session.execute(
            delete(UserPrincipal).where(
                UserPrincipal.user_id == user_id,
                UserPrincipal.principal_id.in_(stale_principal_ids),
            )
        )

    for principal in principals:
        if principal.id in existing_principal_ids:
            continue
        session.add(UserPrincipal(user_id=user_id, principal_id=principal.id))


def _read_token_expiration(claims: dict[str, object]) -> datetime | None:
    exp = claims.get("exp")
    if isinstance(exp, int) and not isinstance(exp, bool):
        return datetime.fromtimestamp(exp, tz=UTC)
    return None


def _resolve_request_persisted_actor(
    *,
    request: Request,
    session: Session,
    actor: CurrentActor,
) -> CurrentActor:
    if getattr(request.state, "persisted_actor_resolved", False):
        cached_actor = getattr(request.state, "persisted_actor", None)
        if isinstance(cached_actor, CurrentActor):
            return cached_actor

    try:
        persisted_actor = ensure_actor_persisted(session, actor)
        session.commit()
    except (OperationalError, ProgrammingError):
        persisted_actor = actor
    request.state.persisted_actor = persisted_actor
    request.state.persisted_actor_resolved = True
    return persisted_actor
