"""Add user-scoped Jira OAuth credential persistence.

Revision ID: 20260330_0011
Revises: 20260328_0012
Create Date: 2026-03-30 12:00:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = "20260330_0011"
down_revision = "20260328_0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "connector_user_oauth_credentials",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("connector_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("connectors.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("resource_url", sa.Text(), nullable=True),
        sa.Column("cloud_id", sa.String(length=255), nullable=True),
        sa.Column("external_account_id", sa.String(length=255), nullable=True),
        sa.Column("display_name", sa.String(length=255), nullable=True),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("scopes_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("refresh_token", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=64), nullable=False, server_default="connected"),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("connector_id", "user_id", "provider", name="uq_connector_user_oauth_connector_user_provider"),
    )
    op.create_index(
        "ix_connector_user_oauth_connector_user",
        "connector_user_oauth_credentials",
        ["connector_id", "user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_connector_user_oauth_connector_user", table_name="connector_user_oauth_credentials")
    op.drop_table("connector_user_oauth_credentials")
