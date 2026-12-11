"""Resurface the current version's release announcement.

The bell lists the 30 newest notifications by creation time. When a version's
announcement already existed, its notifications kept their old timestamp and
read state, so newly appended notes never surfaced. Mark them unread and new.

Revision ID: notifications19
Revises: nextupmovies
"""

import os

from alembic import op
import sqlalchemy as sa

revision = "notifications19"
down_revision = "nextupmovies"
branch_labels = None
depends_on = None

VERSION_FILE = "/app/VERSION"


def _version() -> str:
    try:
        with open(VERSION_FILE, encoding="utf-8") as handle:
            from_file = handle.read().strip()
        if from_file:
            return from_file
    except OSError:
        pass
    return os.environ.get("APP_VERSION", "dev").strip() or "dev"


def upgrade() -> None:
    op.get_bind().execute(
        sa.text("""
            UPDATE notifications SET is_read = false, created_at = now()
            WHERE release_announcement_id IN (
                SELECT id FROM release_announcements WHERE version = :version
            )
        """),
        {"version": _version()},
    )


def downgrade() -> None:
    pass
