"""Re-announce homepage features under the running image's version.

Earlier migrations took the version from APP_VERSION, which container updaters
carry over stale from the previous image, so the announcements were attached to
an already-read release. The baked /app/VERSION file always matches the image.

Revision ID: notifications18
Revises: homefeatures_merge
"""

import os

from alembic import op
import sqlalchemy as sa

revision = "notifications18"
down_revision = "homefeatures_merge"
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
    changed = False
    for title, body in ITEMS:
        appended = f"\n\n{title}: {body}"
        result = bind.execute(
            sa.text("""
                INSERT INTO release_announcements (version, title, body)
                VALUES (:version, :title, :body)
                ON CONFLICT (version) DO UPDATE
                SET body = release_announcements.body || :appended
                WHERE position(:body in release_announcements.body) = 0
            """),
            {"version": version, "title": title, "body": body, "appended": appended},
        )
        changed = changed or result.rowcount > 0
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
    if changed:
        bind.execute(
            sa.text(
                "UPDATE notifications SET is_read = false "
                "WHERE release_announcement_id = :announcement_id AND is_read"
            ),
            {"announcement_id": announcement_id},
        )


def downgrade() -> None:
    pass
