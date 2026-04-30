from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.db.models import IdentityProvider

UserRole = Literal["admin", "member"]


class AdminUserSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    display_name: str
    profile_image_url: str | None = None
    identity_provider: IdentityProvider
    external_subject: str
    is_active: bool
    is_admin: bool
    is_auditor: bool
    role: UserRole
    last_login_at: datetime | None
    created_at: datetime
    updated_at: datetime


class CreateAdminUserRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    display_name: str = Field(min_length=1, max_length=255)
    role: UserRole = "member"


class UpdateAdminUserRequest(BaseModel):
    role: UserRole
