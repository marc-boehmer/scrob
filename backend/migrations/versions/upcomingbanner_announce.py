"""Announce upcoming season and movie banners.

Revision ID: upcomingbanner
Revises: recsource
"""

import os

from alembic import op
import sqlalchemy as sa

revision = "upcomingbanner"
down_revision = "recsource"
branch_labels = None
depends_on = None

TITLE = "See upcoming seasons and movies"
BODY = (
    "Show pages now highlight upcoming seasons, and movie pages highlight upcoming "
    "movies in the same collection. Release dates are shown when available."
)
APPENDED = f"\n\n{TITLE}: {BODY}"


def _version() -> str:
    try:
        with open("/app/VERSION", encoding="utf-8") as handle:
            version = handle.read().strip()
        if version:
            return version
    except OSError:
        pass
    return os.environ.get("APP_VERSION", "dev").strip() or "dev"


def upgrade() -> None:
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
        sa.text("SELECT id FROM release_announcements WHERE version = :version"),
        {"version": version},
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
            sa.text("UPDATE notifications SET is_read = false WHERE release_announcement_id = :id AND is_read"),
            {"id": announcement_id},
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
