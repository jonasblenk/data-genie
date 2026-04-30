"""Add stored connector credential values.

Revision ID: 20260401_0012
Revises: 20260330_0011
Create Date: 2026-04-01 12:35:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "20260401_0012"
down_revision = "20260330_0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("connector_credentials", sa.Column("stored_value", sa.Text(), nullable=True))
    op.alter_column("connector_credentials", "secret_ref", existing_type=sa.Text(), nullable=True)


def downgrade() -> None:
    op.alter_column("connector_credentials", "secret_ref", existing_type=sa.Text(), nullable=False)
    op.drop_column("connector_credentials", "stored_value")