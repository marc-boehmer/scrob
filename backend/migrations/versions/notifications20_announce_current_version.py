"""Announce this release's Next Up and homepage features under the running version.

Earlier announcements were filed under the version "dev", which users had
already been notified about. Announce them again under the real image version.

Revision ID: notifications20
Revises: notifications19
"""

import os

from alembic import op
import sqlalchemy as sa

revision = "notifications20"
down_revision = "notifications19"
branch_labels = None
depends_on = None

VERSION_FILE = "/app/VERSION"
ITEMS = [
    (
        "Personalized recommendations on your homepage",
        "Your homepage now recommends movies and TV shows based on your highest-rated "
        "titles and recent watches. Already watched, collected, or dropped titles are excluded.",
    ),
    (
        "Choose whether Next Up appears on your homepage",
        "You can now hide Next Up on your homepage in Display Settings. "
        "The Next Up page remains available from Settings.",
    ),
    (
        "Hide individual shows from Next Up on your homepage",
        "Use the hide button on a show in the Next Up page to remove it from the homepage "
        "Next Up section only. It stays on the Next Up page, where you can show it on the homepage again.",
    ),
    (
        "Next Up now includes movie sequels",
        "When a movie in a collection that you rated above 5 has a newer part that is already released "
        "and unwatched, it now appears in Next Up on your homepage and on the Next Up page. "
        "Use the button on its card to drop the movie, or to stop a whole collection from appearing in Next Up.",
    ),
]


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
    bind = op.get_bind()
    version = _version()
    for title, body in ITEMS:
        bind.execute(
            sa.text("""
                INSERT INTO release_announcements (version, title, body)
                VALUES (:version, :title, :body)
                ON CONFLICT (version) DO UPDATE
                SET body = release_announcements.body || :appended
                WHERE position(:body in release_announcements.body) = 0
            """),
            {"version": version, "title": title, "body": body, "appended": f"\n\n{title}: {body}"},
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


def downgrade() -> None:
    pass
