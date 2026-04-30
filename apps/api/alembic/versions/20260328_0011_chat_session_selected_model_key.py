"""Add selected model key to chat sessions.

Revision ID: 20260328_0011
Revises: 20260326_0010
Create Date: 2026-03-28 12:00:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "20260328_0011"
down_revision = "20260326_0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chat_sessions", sa.Column("selected_model_key", sa.String(length=128), nullable=True))


def downgrade() -> None:
    op.drop_column("chat_sessions", "selected_model_key")
