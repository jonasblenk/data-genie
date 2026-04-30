from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class AuthProviderConfig(BaseModel):
    mode: str
    issuer_url: str | None = None
    client_id: str | None = None
    audience: str | None = None
    hosted_domain: str | None = None


class SessionUser(BaseModel):
    email: str
    display_name: str
    profile_image_url: str | None = None
    identity_provider: str
    is_admin: bool
    is_auditor: bool
    principal_ids: list[str]


class SessionInfo(BaseModel):
    authenticated: bool
    request_id: str
    auth_mode: str
    provider: AuthProviderConfig
    user: SessionUser | None = None
    token_expires_at: datetime | None = None
    issued_at: datetime


class GoogleSsoCodeExchangeRequest(BaseModel):
    code: str
    code_verifier: str
    redirect_uri: str


class GoogleSsoCodeExchangeResponse(BaseModel):
    ok: bool = True
