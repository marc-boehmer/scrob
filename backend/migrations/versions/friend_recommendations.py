"""Friend recommendation lists and release announcement.

Revision ID: friendrec
Revises: ratingreminder
"""

import os

from alembic import op
import sqlalchemy as sa

revision = "friendrec"
down_revision = "ratingreminder"
branch_labels = None
depends_on = None

TITLE = "Recommendations from friends"
BODY = (
    "Friends can recommend movies and shows when sharing them with you. "
    "Find them in your private recommendation lists, dismiss titles you don't want to watch, "
    "and choose whether to add recommendations you have already watched. "
    "Titles are removed when you mark them watched in Scrob."
)


def upgrade() -> None:
    op.add_column("lists", sa.Column("recommendation_type", sa.String(10), nullable=True))
    op.create_index("uq_lists_user_recommendation_type", "lists", ["user_id", "recommendation_type"], unique=True)
    op.create_table(
        "list_recommendations",
        sa.Column("item_id", sa.Integer, sa.ForeignKey("list_items.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    )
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
    bind.execute(sa.text("""
        INSERT INTO notifications (user_id, actor_id, type, release_announcement_id, is_read)
        SELECT users.id, NULL, 'release_announcement', a.id, false
        FROM users JOIN release_announcements a ON a.version = :version
        WHERE NOT EXISTS (
            SELECT 1 FROM notifications n WHERE n.user_id = users.id AND n.release_announcement_id = a.id
        )
    """), {"version": version})
    bind.execute(sa.text("""
        UPDATE notifications SET is_read = false, created_at = now()
        WHERE release_announcement_id IN (
            SELECT id FROM release_announcements WHERE version = :version
        )
    """), {"version": version})


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release_announcements WHERE title = :title AND body = :body"),
                 {"title": TITLE, "body": BODY})
    bind.execute(sa.text(
        "UPDATE release_announcements SET body = replace(body, :appended, '') "
        "WHERE position(:appended in body) > 0"
    ), {"appended": f"\n\n{TITLE}: {BODY}"})
    op.drop_table("list_recommendations")
    op.drop_index("uq_lists_user_recommendation_type", table_name="lists")
    op.drop_column("lists", "recommendation_type")
