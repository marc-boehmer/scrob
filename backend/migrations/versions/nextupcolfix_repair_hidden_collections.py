"""Repair the Next Up hidden collections column if an earlier migration missed it.

Revision ID: nextupcolfix
Revises: notifications20
"""

from alembic import op

revision = "nextupcolfix"
down_revision = "notifications20"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE user_settings ADD COLUMN IF NOT EXISTS "
        "next_up_hidden_collections JSONB DEFAULT '[]'::jsonb"
    )


def downgrade() -> None:
    # The column belongs to nextupmovies, so downgrading this repair must keep it.
    pass
