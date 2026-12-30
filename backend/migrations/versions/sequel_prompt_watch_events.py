"""Track movie watches considered for sequel suggestions."""

from alembic import op
import sqlalchemy as sa

revision = "sequelprompt"
down_revision = "listbulkactions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "watch_events",
        sa.Column("sequel_prompt_processed", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.execute("UPDATE watch_events SET sequel_prompt_processed = true")


def downgrade() -> None:
    op.drop_column("watch_events", "sequel_prompt_processed")
