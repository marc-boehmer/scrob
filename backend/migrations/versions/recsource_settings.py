"""Store recommendation source choices and announce them.

Revision ID: recsource
Revises: nextupcolfix
"""

import os

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "recsource"
down_revision = "nextupcolfix"
branch_labels = None
depends_on = None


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
    op.create_table(
        "recommendation_source_settings",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("media_type", sa.String(10), primary_key=True),
        sa.Column("excluded_ids", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("rotation", sa.Integer(), nullable=False, server_default="0"),
    )
    bind = op.get_bind()
    title = "Choose your recommendation sources"
    body = (
        "On the recommended movies and shows pages, you can now exclude source titles, "
        "restore them later, or refresh the selection to use other eligible titles."
    )
    version = _version()
    bind.execute(sa.text("""
        INSERT INTO release_announcements (version, title, body)
        VALUES (:version, :title, :body)
        ON CONFLICT (version) DO UPDATE
        SET body = release_announcements.body || :appended
        WHERE position(:body in release_announcements.body) = 0
    """), {"version": version, "title": title, "body": body, "appended": f"\n\n{title}: {body}"})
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
    bind.execute(sa.text("""
        UPDATE notifications SET is_read = false, created_at = now()
        WHERE release_announcement_id = :announcement_id
    """), {"announcement_id": announcement_id})


def downgrade() -> None:
    op.drop_table("recommendation_source_settings")
