"""Rename connector credential fields to env_ref and value.

Revision ID: 20260401_0013
Revises: 20260401_0012
Create Date: 2026-04-01 13:15:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "20260401_0013"
down_revision = "20260401_0012"
branch_labels = None
depends_on = None


CONSTRAINT_NAME = "ck_connector_credentials_env_ref_xor_value"


def upgrade() -> None:
    op.alter_column(
        "connector_credentials",
        "secret_ref",
        new_column_name="env_ref",
        existing_type=sa.Text(),
        existing_nullable=True,
    )
    op.alter_column(
        "connector_credentials",
        "stored_value",
        new_column_name="value",
        existing_type=sa.Text(),
        existing_nullable=True,
    )
    op.create_check_constraint(
        CONSTRAINT_NAME,
        "connector_credentials",
        sa.text("(env_ref IS NOT NULL AND value IS NULL) OR (env_ref IS NULL AND value IS NOT NULL)"),
    )


def downgrade() -> None:
    op.drop_constraint(CONSTRAINT_NAME, "connector_credentials", type_="check")
    op.alter_column(
        "connector_credentials",
        "value",
        new_column_name="stored_value",
        existing_type=sa.Text(),
        existing_nullable=True,
    )
    op.alter_column(
        "connector_credentials",
        "env_ref",
        new_column_name="secret_ref",
        existing_type=sa.Text(),
        existing_nullable=True,
    )