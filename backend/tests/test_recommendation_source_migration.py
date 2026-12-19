import importlib
import os
import unittest
from types import SimpleNamespace

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from routers import media


TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
MIGRATION = importlib.import_module("migrations.versions.recsource_settings")


@unittest.skipUnless(TEST_DATABASE_URL, "TEST_DATABASE_URL is required for PostgreSQL migration tests")
class RecommendationSourceMigrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine(TEST_DATABASE_URL)
        self.connection = await self.engine.connect()
        await self.connection.execute(text("CREATE TEMP TABLE users (id integer PRIMARY KEY)"))
        await self.connection.execute(text("""
            CREATE TEMP TABLE release_announcements (
                id serial PRIMARY KEY, version text UNIQUE, title text, body text
            )
        """))
        await self.connection.execute(text("""
            CREATE TEMP TABLE notifications (
                user_id integer, actor_id integer, type text, release_announcement_id integer,
                is_read boolean, created_at timestamp DEFAULT now()
            )
        """))
        await self.connection.execute(text("SET LOCAL search_path TO pg_temp, public"))
        await self.connection.execute(text("INSERT INTO users (id) VALUES (1), (2)"))

        def upgrade(connection):
            with Operations.context(MigrationContext.configure(connection)):
                MIGRATION.upgrade()

        await self.connection.run_sync(upgrade)
        self.session = AsyncSession(bind=self.connection, join_transaction_mode="create_savepoint")

    async def asyncTearDown(self):
        await self.session.close()
        await self.connection.rollback()
        await self.connection.close()
        await self.engine.dispose()

    async def test_migration_announces_and_choices_are_isolated_and_persistent(self):
        self.assertEqual(await self.connection.scalar(text("SELECT count(*) FROM notifications")), 2)
        self.assertIn("exclude", await self.connection.scalar(text("SELECT body FROM release_announcements")))
        await media.update_recommendation_source_settings(
            "movie", media.RecommendationSourceAction(action="exclude", tmdb_id=42),
            self.session, SimpleNamespace(id=1),
        )
        await media.update_recommendation_source_settings(
            "movie", media.RecommendationSourceAction(action="refresh"),
            self.session, SimpleNamespace(id=1),
        )
        await media.update_recommendation_source_settings(
            "series", media.RecommendationSourceAction(action="exclude", tmdb_id=42),
            self.session, SimpleNamespace(id=2),
        )
        first = await media._recommendation_preferences(self.session, 1)
        second = await media._recommendation_preferences(self.session, 2)
        self.assertEqual((first["movie"].excluded_ids, first["movie"].rotation), ([42], 1))
        self.assertNotIn("series", first)
        self.assertEqual((second["series"].excluded_ids, second["series"].rotation), ([42], 0))
        self.assertNotIn("movie", second)
        await media.update_recommendation_source_settings(
            "movie", media.RecommendationSourceAction(action="restore", tmdb_id=42),
            self.session, SimpleNamespace(id=1),
        )
        self.assertEqual((await media._recommendation_preferences(self.session, 1))["movie"].excluded_ids, [])
