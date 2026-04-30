"""Add chat session pagination index.

Revision ID: 20260328_0012
Revises: 20260328_0011
Create Date: 2026-03-28 13:30:00
"""

from __future__ import annotations

from alembic import op


revision = "20260328_0012"
down_revision = "20260328_0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_chat_sessions_user_updated_created_id",
        "chat_sessions",
        ["user_id", "updated_at", "created_at", "id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_chat_sessions_user_updated_created_id", table_name="chat_sessions")
