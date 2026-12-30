"""Add per-device web push notifications and announce the feature.

Revision ID: webpush
Revises: listcopy
"""

import os

from alembic import op
import sqlalchemy as sa

revision = "webpush"
down_revision = "listcopy"
branch_labels = None
depends_on = None

TITLE = "Push notifications on your devices"
BODY = (
    "You can now enable push notifications in Settings on each supported device "
    "to receive Scrob notifications even when the app is closed."
)


def upgrade() -> None:
    op.create_table(
        "web_push_keys",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("private_key", sa.Text(), nullable=False),
        sa.Column("public_key", sa.Text(), nullable=False),
        sa.CheckConstraint("id = 1", name="ck_web_push_keys_singleton"),
    )
    op.create_table(
        "web_push_subscriptions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("endpoint", sa.Text(), nullable=False, unique=True),
        sa.Column("p256dh", sa.String(128), nullable=False),
        sa.Column("auth", sa.String(128), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_web_push_subscriptions_user_id", "web_push_subscriptions", ["user_id"])
    op.create_table(
        "web_push_deliveries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("subscription_id", sa.Integer(), sa.ForeignKey("web_push_subscriptions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("notification_id", sa.Integer(), sa.ForeignKey("notifications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("subscription_id", "notification_id"),
    )
    op.create_index("ix_web_push_deliveries_next_attempt_at", "web_push_deliveries", ["next_attempt_at"])
    op.execute("""
        CREATE FUNCTION queue_web_push_notification() RETURNS trigger AS $$
        BEGIN
            INSERT INTO web_push_deliveries (subscription_id, notification_id)
            SELECT id, NEW.id FROM web_push_subscriptions WHERE user_id = NEW.user_id
            ON CONFLICT (subscription_id, notification_id) DO NOTHING;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
    """)
    op.execute("""
        CREATE TRIGGER notifications_queue_web_push AFTER INSERT ON notifications
        FOR EACH ROW EXECUTE FUNCTION queue_web_push_notification()
    """)
    op.execute("""
        CREATE TRIGGER announcements_queue_web_push
        AFTER UPDATE OF is_read, created_at ON notifications
        FOR EACH ROW
        WHEN (NEW.type = 'release_announcement' AND NOT NEW.is_read
              AND (OLD.is_read OR NEW.created_at IS DISTINCT FROM OLD.created_at))
        EXECUTE FUNCTION queue_web_push_notification()
    """)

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
    op.execute("DROP TRIGGER announcements_queue_web_push ON notifications")
    op.execute("DROP TRIGGER notifications_queue_web_push ON notifications")
    op.execute("DROP FUNCTION queue_web_push_notification()")
    op.drop_table("web_push_deliveries")
    op.drop_table("web_push_subscriptions")
    op.drop_table("web_push_keys")
