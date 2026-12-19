import importlib
import os
import unittest

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine


TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
MIGRATION = importlib.import_module("migrations.versions.nextupcolfix_repair_hidden_collections")


@unittest.skipUnless(TEST_DATABASE_URL, "TEST_DATABASE_URL is required for PostgreSQL migration tests")
class NextUpCollectionRepairTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine(TEST_DATABASE_URL)
        self.connection = await self.engine.connect()
        await self.connection.execute(text("CREATE TEMPORARY TABLE user_settings (id integer PRIMARY KEY)"))

    async def asyncTearDown(self):
        await self.connection.close()
        await self.engine.dispose()

    async def migrate(self, direction):
        def run(connection):
            with Operations.context(MigrationContext.configure(connection)):
                getattr(MIGRATION, direction)()

        await self.connection.run_sync(run)

    async def test_missing_column_is_created_with_empty_default(self):
        await self.connection.execute(text("INSERT INTO user_settings (id) VALUES (1)"))
        await self.migrate("upgrade")
        value = await self.connection.scalar(text("SELECT next_up_hidden_collections FROM user_settings WHERE id = 1"))
        self.assertEqual(value, [])

    async def test_existing_values_survive_upgrade_and_downgrade(self):
        await self.migrate("upgrade")
        await self.connection.execute(text(
            "INSERT INTO user_settings (id, next_up_hidden_collections) VALUES (1, '[42]'::jsonb)"
        ))
        await self.migrate("upgrade")
        await self.migrate("downgrade")
        value = await self.connection.scalar(text("SELECT next_up_hidden_collections FROM user_settings WHERE id = 1"))
        self.assertEqual(value, [42])
