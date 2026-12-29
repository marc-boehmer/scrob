"""Add per-user rating reminders.

Revision ID: ratingreminder
Revises: upcomingbanner
"""

from alembic import op
import sqlalchemy as sa

revision = "ratingreminder"
down_revision = "upcomingbanner"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("user_settings", sa.Column("rating_reminders", sa.Boolean(), nullable=False, server_default="true"))
    op.add_column("user_settings", sa.Column("rating_reminders_since", sa.DateTime(), nullable=False, server_default=sa.func.now()))
    op.create_table(
        "rating_reminders",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("target", sa.String(40), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("rating_reminders")
    op.drop_column("user_settings", "rating_reminders_since")
    op.drop_column("user_settings", "rating_reminders")
