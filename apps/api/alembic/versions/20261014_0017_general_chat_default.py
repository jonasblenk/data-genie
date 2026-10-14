"""Use ordinary chat as the default for new conversations.

Existing accounts, conversations and historical source tables are preserved.
"""

from alembic import op

revision = "20261014_0017"
down_revision = "e014d5feab9c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("chat_sessions", "chat_mode", server_default="general")


def downgrade() -> None:
    op.alter_column("chat_sessions", "chat_mode", server_default="grounded")
