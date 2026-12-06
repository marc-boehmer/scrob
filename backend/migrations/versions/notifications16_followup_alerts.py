"""Track follow-up alerts and announce the feature.

Revision ID: notifications16
Revises: notifications15
"""

import os

from alembic import op
import sqlalchemy as sa

revision = "notifications16"
down_revision = "notifications15"
branch_labels = None
depends_on = None

TITLE = "New season and movie follow-up alerts"
BODY = (
    "Scrob now notifies you about upcoming and released seasons of watched or "
    "watchlisted shows, and movies in the same TMDB collection as watched or "
    "watchlisted movies. The Release dates notification setting controls these alerts."
)
APPENDED = f"\n\n{TITLE}: {BODY}"


def upgrade() -> None:
    op.create_table(
        "followup_scans",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("media_type", sa.String(10), nullable=False),
        sa.Column("tmdb_id", sa.Integer, nullable=False),
        sa.Column("checked_at", sa.DateTime),
        sa.UniqueConstraint("user_id", "media_type", "tmdb_id"),
    )
    op.create_table(
        "followup_alerts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_key", sa.String(100), nullable=False),
        sa.Column("announced", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("released", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.UniqueConstraint("user_id", "event_key"),
    )
    bind = op.get_bind()
    version = os.environ.get("APP_VERSION", "dev").strip() or "dev"
    bind.execute(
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
    bind.execute(sa.text("""
        INSERT INTO notifications (user_id, actor_id, type, release_announcement_id, is_read)
        SELECT users.id, NULL, 'release_announcement', :announcement_id, false FROM users
        WHERE NOT EXISTS (
            SELECT 1 FROM notifications WHERE notifications.user_id = users.id
            AND notifications.release_announcement_id = :announcement_id
        )
    """), {"announcement_id": announcement_id})


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release_announcements WHERE title = :title AND body = :body"),
                 {"title": TITLE, "body": BODY})
    bind.execute(sa.text(
        "UPDATE release_announcements SET body = replace(body, :appended, '') "
        "WHERE position(:appended in body) > 0"
    ), {"appended": APPENDED})
    op.drop_table("followup_alerts")
    op.drop_table("followup_scans")
