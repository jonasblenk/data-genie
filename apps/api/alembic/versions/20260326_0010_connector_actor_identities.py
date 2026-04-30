"""Add connector-scoped actor identity persistence.

Revision ID: 20260326_0010
Revises: 20260324_0009
Create Date: 2026-03-26 16:00:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = "20260326_0010"
down_revision = "20260324_0009"
branch_labels = None
depends_on = None


connector_actor_identity_kind = postgresql.ENUM(
    "jira_account",
    name="connector_actor_identity_kind",
    create_type=False,
)
connector_actor_principal_kind = postgresql.ENUM(
    "jira_group",
    "jira_application_role",
    "jira_project_role",
    name="connector_actor_principal_kind",
    create_type=False,
)


def upgrade() -> None:
    connector_actor_identity_kind.create(op.get_bind(), checkfirst=True)
    connector_actor_principal_kind.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "connector_actor_identities",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("connector_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("connectors.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("identity_kind", connector_actor_identity_kind, nullable=False),
        sa.Column("external_user_id", sa.String(length=255), nullable=False),
        sa.Column("external_email", sa.String(length=320), nullable=True),
        sa.Column("display_name", sa.String(length=255), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("connector_id", "user_id", "identity_kind", name="uq_connector_actor_identity_user_kind"),
        sa.UniqueConstraint(
            "connector_id",
            "identity_kind",
            "external_user_id",
            name="uq_connector_actor_identity_external_user",
        ),
    )
    op.create_index(
        "ix_connector_actor_identities_connector_user",
        "connector_actor_identities",
        ["connector_id", "user_id"],
        unique=False,
    )

    op.create_table(
        "connector_actor_principals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "connector_actor_identity_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("connector_actor_identities.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("principal_kind", connector_actor_principal_kind, nullable=False),
        sa.Column("external_principal_id", sa.String(length=255), nullable=False),
        sa.Column("display_name", sa.String(length=255), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint(
            "connector_actor_identity_id",
            "principal_kind",
            "external_principal_id",
            name="uq_connector_actor_principal_identity_kind_external",
        ),
    )
    op.create_index(
        "ix_connector_actor_principals_identity",
        "connector_actor_principals",
        ["connector_actor_identity_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_connector_actor_principals_identity", table_name="connector_actor_principals")
    op.drop_table("connector_actor_principals")
    op.drop_index("ix_connector_actor_identities_connector_user", table_name="connector_actor_identities")
    op.drop_table("connector_actor_identities")

    connector_actor_principal_kind.drop(op.get_bind(), checkfirst=True)
    connector_actor_identity_kind.drop(op.get_bind(), checkfirst=True)
