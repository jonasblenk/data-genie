from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.service import (
    CurrentActor,
    PrincipalMembership,
    _replace_user_principal_memberships,
    _upsert_principals,
    build_user_principal_id,
    ensure_actor_persisted,
)
from app.db.models import AuditActorType, AuditEvent, IdentityProvider, PrincipalType, User


@dataclass(slots=True)
class AdminUserService:
    session: Session

    def list_users(self) -> list[dict[str, object]]:
        users = self.session.execute(select(User).order_by(User.display_name.asc(), User.email.asc())).scalars().all()
        return [self._serialize_user(user) for user in users]

    def create_user(
        self,
        *,
        email: str,
        display_name: str,
        role: str,
        actor: CurrentActor,
        request_id: str,
    ) -> dict[str, object]:
        normalized_email = email.strip().lower()
        normalized_display_name = display_name.strip()
        self._validate_user_input(email=normalized_email, display_name=normalized_display_name)
        existing_user = self.session.execute(
            select(User).where(
                (User.email == normalized_email)
                | (
                    (User.identity_provider == IdentityProvider.DEVELOPMENT)
                    & (User.external_subject == normalized_email)
                )
            )
        ).scalar_one_or_none()
        if existing_user is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A user with this email already exists.")

        persisted_actor = ensure_actor_persisted(self.session, actor)
        user = User(
            email=normalized_email,
            display_name=normalized_display_name,
            identity_provider=IdentityProvider.DEVELOPMENT,
            external_subject=normalized_email,
            is_active=True,
            is_admin=role == "admin",
            is_auditor=False,
            last_login_at=None,
        )
        self.session.add(user)
        self.session.flush()
        self._sync_memberships(user)
        self.session.add(
            AuditEvent(
                event_name="admin.user.created",
                actor_type=AuditActorType.USER,
                actor_id=actor.email,
                request_id=request_id,
                target_type="user",
                target_id=str(user.id),
                metadata_json={
                    "email": user.email,
                    "identity_provider": user.identity_provider.value,
                    "role": "admin" if user.is_admin else "member",
                    "created_by_user_id": None if persisted_actor.user_id is None else str(persisted_actor.user_id),
                },
            )
        )
        self.session.commit()
        self.session.refresh(user)
        return self._serialize_user(user)

    def update_user_role(
        self,
        *,
        user_id: UUID,
        role: str,
        actor: CurrentActor,
        request_id: str,
    ) -> dict[str, object]:
        user = self._get_user_model(user_id)
        next_is_admin = role == "admin"
        if user.is_admin and not next_is_admin and self._count_admin_users() <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="The last admin user cannot be demoted.",
            )

        persisted_actor = ensure_actor_persisted(self.session, actor)
        user.is_admin = next_is_admin
        self._sync_memberships(user)
        self.session.add(
            AuditEvent(
                event_name="admin.user.role_updated",
                actor_type=AuditActorType.USER,
                actor_id=actor.email,
                request_id=request_id,
                target_type="user",
                target_id=str(user.id),
                metadata_json={
                    "email": user.email,
                    "role": "admin" if user.is_admin else "member",
                    "updated_by_user_id": None if persisted_actor.user_id is None else str(persisted_actor.user_id),
                },
            )
        )
        self.session.commit()
        self.session.refresh(user)
        return self._serialize_user(user)

    def delete_user(
        self,
        *,
        user_id: UUID,
        actor: CurrentActor,
        request_id: str,
    ) -> None:
        user = self._get_user_model(user_id)
        if user.is_admin and self._count_admin_users() <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="The last admin user cannot be deleted.",
            )

        persisted_actor = ensure_actor_persisted(self.session, actor)
        self.session.add(
            AuditEvent(
                event_name="admin.user.deleted",
                actor_type=AuditActorType.USER,
                actor_id=actor.email,
                request_id=request_id,
                target_type="user",
                target_id=str(user.id),
                metadata_json={
                    "email": user.email,
                    "role": "admin" if user.is_admin else "member",
                    "deleted_by_user_id": None if persisted_actor.user_id is None else str(persisted_actor.user_id),
                },
            )
        )
        self.session.delete(user)
        self.session.commit()

    def _get_user_model(self, user_id: UUID) -> User:
        user = self.session.execute(select(User).where(User.id == user_id)).scalar_one_or_none()
        if user is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
        return user

    def _count_admin_users(self) -> int:
        return int(
            self.session.execute(select(func.count()).select_from(User).where(User.is_admin.is_(True))).scalar_one()
            or 0
        )

    def _sync_memberships(self, user: User) -> None:
        memberships = (
            PrincipalMembership(
                principal_type=PrincipalType.USER,
                external_id=build_user_principal_id(user.email),
                display_name=user.display_name,
            ),
        )
        principals = _upsert_principals(
            session=self.session,
            provider=user.identity_provider,
            memberships=memberships,
        )
        _replace_user_principal_memberships(session=self.session, user_id=user.id, principals=principals)

    def _serialize_user(self, user: User) -> dict[str, object]:
        return {
            "id": user.id,
            "email": user.email,
            "display_name": user.display_name,
            "profile_image_url": user.profile_image_url,
            "identity_provider": user.identity_provider,
            "external_subject": user.external_subject,
            "is_active": user.is_active,
            "is_admin": user.is_admin,
            "is_auditor": user.is_auditor,
            "role": "admin" if user.is_admin else "member",
            "last_login_at": user.last_login_at,
            "created_at": user.created_at,
            "updated_at": user.updated_at,
        }

    def _validate_user_input(self, *, email: str, display_name: str) -> None:
        if "@" not in email:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="A valid email is required.")
        if not display_name:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="A display name is required.",
            )
