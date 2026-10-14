from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(slots=True)
class CurrentActor:
    email: str
    display_name: str
    identity_provider: str
    is_admin: bool
    is_auditor: bool
    principal_ids: list[str]
    external_subject: str | None = None
    user_id: UUID | None = None
    token_expires_at: datetime | None = None
    profile_image_url: str | None = None
