"""Cache Jira connector access tokens.

Revision ID: 20260401_0015
Revises: 20260401_0014
Create Date: 2026-04-01 15:45:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "20260401_0015"
down_revision = "20260401_0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("connector_credentials", sa.Column("access_token", sa.Text(), nullable=True))
    op.add_column("connector_credentials", sa.Column("access_token_expires_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("connector_credentials", "access_token_expires_at")
    op.drop_column("connector_credentials", "access_token")