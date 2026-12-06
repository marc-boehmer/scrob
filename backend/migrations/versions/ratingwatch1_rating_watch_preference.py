"""Add a per-user default for marking titles watched when rating.

Revision ID: ratingwatch1
Revises: 9f3e51c7ab24, b6c7d8e9f0a1, m7n8o9p0q1r2, notifications16,
          s3t4u5v6w7x8, wetrakr429, y9z0a1b2c3d4, z0a1b2c3d4e5
"""

from alembic import op
import sqlalchemy as sa


revision = "ratingwatch1"
down_revision = (
    "9f3e51c7ab24",
    "b6c7d8e9f0a1",
    "m7n8o9p0q1r2",
    "notifications16",
    "s3t4u5v6w7x8",
    "wetrakr429",
    "y9z0a1b2c3d4",
    "z0a1b2c3d4e5",
)
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "user_settings",
        sa.Column("rating_mark_watched_default", sa.Boolean(), nullable=False, server_default="true"),
    )


def downgrade() -> None:
    op.drop_column("user_settings", "rating_mark_watched_default")
