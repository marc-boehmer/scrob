"""Announce public list copying.

Revision ID: listcopy
Revises: friendrec
"""

import os

from alembic import op
import sqlalchemy as sa

revision = "listcopy"
down_revision = "friendrec"
branch_labels = None
depends_on = None

TITLE = "Copy public lists to your own lists"
BODY = (
    "You can now copy a public list into your own private lists. "
    "The copy includes its movies and shows and can be edited without changing the original."
)


def upgrade() -> None:
    try:
        with open("/app/VERSION", encoding="utf-8") as handle:
            version = handle.read().strip()
    except OSError:
        version = ""
    version = version or os.environ.get("APP_VERSION", "dev").strip() or "dev"
    bind = op.get_bind()
    bind.execute(sa.text("""
        INSERT INTO release_announcements (version, title, body)
        VALUES (:version, :title, :body)
        ON CONFLICT (version) DO UPDATE
        SET body = release_announcements.body || :appended
        WHERE position(:body in release_announcements.body) = 0
    """), {"version": version, "title": TITLE, "body": BODY, "appended": f"\n\n{TITLE}: {BODY}"})
    announcement_id = bind.execute(
        sa.text("SELECT id FROM release_announcements WHERE version = :version"),
        {"version": version},
    ).scalar_one()
    bind.execute(sa.text("""
        INSERT INTO notifications (user_id, actor_id, type, release_announcement_id, is_read)
        SELECT users.id, NULL, 'release_announcement', :announcement_id, false FROM users
        WHERE NOT EXISTS (
            SELECT 1 FROM notifications WHERE notifications.user_id = users.id
            AND notifications.release_announcement_id = :announcement_id
        )
    """), {"announcement_id": announcement_id})
    bind.execute(sa.text("""
        UPDATE notifications SET is_read = false, created_at = now()
        WHERE release_announcement_id = :announcement_id
    """), {"announcement_id": announcement_id})


def downgrade() -> None:
    pass
