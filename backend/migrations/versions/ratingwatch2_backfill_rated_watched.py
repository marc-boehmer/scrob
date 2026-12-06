"""Backfill watched history from top-level ratings.

Revision ID: ratingwatch2
Revises: ratingwatch1
"""

from alembic import op
import sqlalchemy as sa


revision = "ratingwatch2"
down_revision = "ratingwatch1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.text("""
        INSERT INTO watch_events
            (user_id, media_id, watched_at, completed, play_count, source)
        SELECT r.user_id, r.media_id, r.rated_at, TRUE, 1, 'manual'
        FROM ratings r
        JOIN media m ON m.id = r.media_id
        WHERE r.rating IS NOT NULL
          AND r.season_number IS NULL
          AND r.episode_order IS NULL
          AND m.media_type = 'movie'
          AND NOT EXISTS (
              SELECT 1 FROM watch_events we
              WHERE we.user_id = r.user_id
                AND we.media_id = r.media_id
                AND we.completed = TRUE
          )
    """))

    op.execute(sa.text("""
        INSERT INTO watch_events
            (user_id, media_id, watched_at, completed, play_count, source)
        SELECT r.user_id, episode.id, r.rated_at, TRUE, 1, 'manual'
        FROM ratings r
        JOIN media rated_show ON rated_show.id = r.media_id
        JOIN shows s
          ON (rated_show.tmdb_id IS NOT NULL AND s.tmdb_id = rated_show.tmdb_id)
          OR (rated_show.tvdb_id IS NOT NULL AND s.tvdb_id = rated_show.tvdb_id)
        JOIN media episode
          ON episode.show_id = s.id
         AND episode.media_type = 'episode'
         AND episode.release_date ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
         AND episode.release_date <= CAST(r.rated_at AS DATE)::text
        WHERE r.rating IS NOT NULL
          AND r.season_number IS NULL
          AND r.episode_order IS NULL
          AND rated_show.media_type = 'series'
          AND NOT EXISTS (
              SELECT 1 FROM watch_events we
              WHERE we.user_id = r.user_id
                AND we.media_id = episode.id
                AND we.completed = TRUE
          )
    """))


def downgrade() -> None:
    # Backfilled watch events are indistinguishable from user-created history.
    # Keep them rather than risking deletion of history written after upgrade.
    pass
