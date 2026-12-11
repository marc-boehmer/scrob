"""Add per-show homepage Next Up hiding and announce it.

Revision ID: nexthomehide
Revises: notifications18
"""

import os

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "nexthomehide"
down_revision = "notifications18"
branch_labels = None
depends_on = None

VERSION_FILE = "/app/VERSION"
TITLE = "Hide individual shows from Next Up on your homepage"
BODY = (
    "Use the hide button on a show in the Next Up page to remove it from the homepage "
    "Next Up section only. It stays on the Next Up page, where you can show it on the homepage again."
)
APPENDED = f"\n\n{TITLE}: {BODY}"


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
    op.add_column(
        "user_settings",
        sa.Column("next_up_home_hidden_shows", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=True),
    )
    bind = op.get_bind()
    version = _version()
    result = bind.execute(
        sa.text("""
            INSERT INTO release_announcements (version, title, body)
            VALUES (:version, :title, :body)
            ON CONFLICT (version) DO UPDATE
            SET body = release_announcements.body || :appended
            WHERE position(:body in release_announcements.body) = 0
        """),
        {"version": version, "title": TITLE, "body": BODY, "appended": APPENDED},
    )
    announcement_id = bind.execute(
        sa.text("SELECT id FROM release_announcements WHERE version = :version"), {"version": version}
    ).scalar_one()
    bind.execute(
        sa.text("""
            INSERT INTO notifications (user_id, actor_id, type, release_announcement_id, is_read)
            SELECT users.id, NULL, 'release_announcement', :announcement_id, false FROM users
            WHERE NOT EXISTS (
                SELECT 1 FROM notifications WHERE notifications.user_id = users.id
                AND notifications.release_announcement_id = :announcement_id
            )
        """),
        {"announcement_id": announcement_id},
    )
    if result.rowcount > 0:
        bind.execute(
            sa.text(
                "UPDATE notifications SET is_read = false "
                "WHERE release_announcement_id = :announcement_id AND is_read"
            ),
            {"announcement_id": announcement_id},
        )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("DELETE FROM release_announcements WHERE title = :title AND body = :body"),
        {"title": TITLE, "body": BODY},
    )
    bind.execute(
        sa.text(
            "UPDATE release_announcements SET body = replace(body, :appended, '') "
            "WHERE position(:appended in body) > 0"
        ),
        {"appended": APPENDED},
    )
    op.drop_column("user_settings", "next_up_home_hidden_shows")
