"""Merge the Lists watchlist into the in-app watchlist.

Revision ID: watchlistmerge
Revises: sequelprompt
"""

from alembic import op
import sqlalchemy as sa

revision = "watchlistmerge"
down_revision = "sequelprompt"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("watchlist_items", sa.Column("season_number", sa.Integer(), nullable=True))
    op.add_column("watchlist_items", sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"))
    op.drop_constraint("uq_watchlist_user_media", "watchlist_items", type_="unique")
    op.create_index(
        "uq_watchlist_user_media_season", "watchlist_items",
        ["user_id", "media_id", sa.text("coalesce(season_number, -1)")], unique=True,
    )
    op.execute("""
        WITH ranked AS (
            SELECT w.id, w.user_id, row_number() OVER (
                PARTITION BY w.user_id ORDER BY w.added_at DESC, w.id DESC
            ) AS position
            FROM watchlist_items w
        ), list_counts AS (
            SELECT l.user_id, count(*) AS total
            FROM lists l JOIN list_items li ON li.list_id = l.id
            JOIN media m ON m.id = li.media_id
            WHERE l.is_watchlist AND m.media_type IN ('movie', 'series', 'episode')
            GROUP BY l.user_id
        )
        UPDATE watchlist_items w
        SET sort_order = ranked.position + COALESCE(list_counts.total, 0)
        FROM ranked LEFT JOIN list_counts ON list_counts.user_id = ranked.user_id
        WHERE w.id = ranked.id
    """)
    op.execute("""
        WITH ranked AS (
            SELECT l.user_id, li.media_id, li.season_number,
                   row_number() OVER (
                       PARTITION BY l.user_id ORDER BY li.sort_order, li.added_at, li.id
                   ) AS position
            FROM lists l
            JOIN list_items li ON li.list_id = l.id
            JOIN media m ON m.id = li.media_id
            WHERE l.is_watchlist AND m.media_type IN ('movie', 'series', 'episode')
        )
        UPDATE watchlist_items w SET sort_order = ranked.position
        FROM ranked
        WHERE w.user_id = ranked.user_id AND w.media_id = ranked.media_id
          AND ranked.season_number IS NULL
    """)
    op.execute("""
        INSERT INTO watchlist_items (user_id, media_id, season_number, sort_order, added_at, note)
        SELECT l.user_id, li.media_id, li.season_number,
               row_number() OVER (PARTITION BY l.user_id ORDER BY li.sort_order, li.added_at, li.id),
               li.added_at, li.notes
        FROM lists l
        JOIN list_items li ON li.list_id = l.id
        JOIN media m ON m.id = li.media_id
        WHERE l.is_watchlist AND m.media_type IN ('movie', 'series', 'episode')
        ON CONFLICT DO NOTHING
    """)
    op.execute("""
        UPDATE user_settings SET trakt_watchlist_synced_keys = NULL,
            mdblist_watchlist_synced_keys = NULL, simkl_watchlist_synced_keys = NULL
    """)
    op.execute("UPDATE media_server_connections SET plex_watchlist_synced_keys = NULL")
    op.execute("DELETE FROM lists WHERE is_watchlist")


def downgrade() -> None:
    raise NotImplementedError("Watchlist consolidation cannot be reversed without losing data")
