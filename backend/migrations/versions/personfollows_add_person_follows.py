"""Follow TMDB people and announce movie-credit alerts.

Revision ID: personfollows
Revises: watchlistmerge
"""

import os

from alembic import op
import sqlalchemy as sa

revision = "personfollows"
down_revision = "watchlistmerge"
branch_labels = None
depends_on = None

TITLE = "Follow movie people"
BODY = (
    "Follow actors, directors and other movie people from their person pages. "
    "Scrob notifies you when a new movie credit is announced and when the movie is released. "
    "The Release dates & follow-ups setting controls these alerts."
)
APPENDED = f"\n\n{TITLE}: {BODY}"


def upgrade() -> None:
    op.create_table(
        "person_follows",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("person_id", sa.Integer, nullable=False),
        sa.Column("name", sa.String(500), nullable=False),
        sa.Column("followed_at", sa.DateTime, server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "person_id"),
    )
    op.create_table(
        "person_movie_states",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("follow_id", sa.Integer, sa.ForeignKey("person_follows.id", ondelete="CASCADE"), nullable=False),
        sa.Column("movie_id", sa.Integer, nullable=False),
        sa.Column("announced", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("released", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.UniqueConstraint("follow_id", "movie_id"),
    )
    bind = op.get_bind()
    try:
        with open("/app/VERSION", encoding="utf-8") as handle:
            version = handle.read().strip()
    except OSError:
        version = ""
    version = version or os.environ.get("APP_VERSION", "dev").strip() or "dev"
    result = bind.execute(sa.text("""
        INSERT INTO release_announcements (version, title, body)
        VALUES (:version, :title, :body)
        ON CONFLICT (version) DO UPDATE
        SET body = release_announcements.body || :appended
        WHERE position(:body in release_announcements.body) = 0
    """), {"version": version, "title": TITLE, "body": BODY, "appended": APPENDED})
    announcement_id = bind.execute(
        sa.text("SELECT id FROM release_announcements WHERE version = :version"), {"version": version}
    ).scalar_one()
    bind.execute(sa.text("""
        INSERT INTO notifications (user_id, actor_id, type, release_announcement_id, is_read)
        SELECT users.id, NULL, 'release_announcement', :announcement_id, false FROM users
        WHERE NOT EXISTS (
            SELECT 1 FROM notifications WHERE notifications.user_id = users.id
            AND notifications.release_announcement_id = :announcement_id
        )
    """), {"announcement_id": announcement_id})
    if result.rowcount > 0:
        bind.execute(sa.text(
            "UPDATE notifications SET is_read = false "
            "WHERE release_announcement_id = :announcement_id AND is_read"
        ), {"announcement_id": announcement_id})


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release_announcements WHERE title = :title AND body = :body"),
                 {"title": TITLE, "body": BODY})
    bind.execute(sa.text(
        "UPDATE release_announcements SET body = replace(body, :appended, '') "
        "WHERE position(:appended in body) > 0"
    ), {"appended": APPENDED})
    op.drop_table("person_movie_states")
    op.drop_table("person_follows")
