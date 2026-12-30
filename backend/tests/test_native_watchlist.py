import os
import unittest
import importlib
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

os.environ.setdefault("SECRET_KEY", "test-secret")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test")

from sqlalchemy import select, text
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.pool import StaticPool

from core import native_watchlist
from core.native_watchlist import (
    add_media_to_watchlist,
    load_watchlist_keys,
    sync_service_watchlist,
)
from models.base import MediaType
from models.media import Media
from models.watchlist import WatchlistItem
from routers import watchlist as watchlist_router


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(type_, compiler, **kw):
    return "JSON"


class NativeWatchlistTests(unittest.IsolatedAsyncioTestCase):
    """Real-SQLite coverage: one shared list, several services reconciling
    against it with their own baselines."""

    async def asyncSetUp(self) -> None:
        import models  # noqa: F401 - registers every table on Base.metadata
        from models.base import Base
        from models.users import User

        self.engine = create_async_engine(
            "sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool,
        )
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.Session = async_sessionmaker(self.engine, expire_on_commit=False)
        self.addAsyncCleanup(self.engine.dispose)

        async with self.Session() as db:
            db.add(User(id=1, email="a@test.local", username="a", api_key="key-a", password_hash="x"))
            for media_id, tmdb_id, kind in ((1, 603, MediaType.movie), (2, 1399, MediaType.series), (3, 550, MediaType.movie)):
                db.add(Media(id=media_id, tmdb_id=tmdb_id, media_type=kind, title=f"t{tmdb_id}"))
            await db.commit()

    def _resolver(self, media_id):
        async def _resolve():
            async with self.Session() as db:
                return await db.get(Media, media_id)
        return _resolve

    async def _keys(self) -> set[str]:
        async with self.Session() as db:
            return set(await load_watchlist_keys(db, 1))

    async def _sync(self, remote, baseline, *, pull=True, push=False, pushed=None):
        async def _push_add(keys, _local):
            if pushed is not None:
                pushed.extend(keys)
            return set()

        async with self.Session() as db:
            result = await sync_service_watchlist(
                db, 1, service="test", remote=remote, baseline=baseline,
                pull_enabled=pull, push_enabled=push, push_add=_push_add,
            )
            await db.commit()
            return result

    async def test_add_is_idempotent(self) -> None:
        async with self.Session() as db:
            await add_media_to_watchlist(db, 1, 1)
            await add_media_to_watchlist(db, 1, 1)
            await db.commit()
            rows = (await db.execute(select(WatchlistItem))).scalars().all()
            self.assertEqual(len(rows), 1)

    async def test_two_services_share_one_list_without_duplicates(self) -> None:
        both = {"movie:603": self._resolver(1)}
        await self._sync(both, None)
        await self._sync({**both, "show:1399": self._resolver(2)}, None)
        self.assertEqual(await self._keys(), {"movie:603", "show:1399"})
        async with self.Session() as db:
            count = len((await db.execute(select(WatchlistItem))).scalars().all())
        self.assertEqual(count, 2)

    async def test_pull_only_service_does_not_remove_another_services_titles(self) -> None:
        # Plex brought movie:603; a pull-only Simkl that never had it must
        # leave it alone, which the old per-service mirror didn't have to.
        await self._sync({"movie:603": self._resolver(1)}, None)
        simkl = await self._sync({"show:1399": self._resolver(2)}, None)
        simkl = await self._sync({"show:1399": self._resolver(2)}, simkl.baseline)
        self.assertEqual(await self._keys(), {"movie:603", "show:1399"})
        self.assertEqual(simkl.baseline, ["show:1399"])

    async def test_pull_only_removal_on_the_service_propagates(self) -> None:
        first = await self._sync({"movie:603": self._resolver(1)}, None)
        result = await self._sync({}, first.baseline)
        self.assertEqual(result.removed, 1)
        self.assertEqual(await self._keys(), set())

    async def test_title_from_one_service_is_pushed_to_another(self) -> None:
        # The hub: Plex adds a title, Trakt (both directions) receives it.
        await self._sync({"movie:603": self._resolver(1)}, None)
        pushed: list[str] = []
        trakt = await self._sync({}, [], push=True, pushed=pushed)
        self.assertEqual(pushed, ["movie:603"])
        self.assertEqual(trakt.baseline, ["movie:603"])

    async def test_failed_import_stays_out_of_the_baseline(self) -> None:
        async def _broken():
            raise RuntimeError("tmdb down")

        result = await self._sync({"movie:550": _broken}, None)
        self.assertEqual(result.added, 0)
        self.assertEqual(result.baseline, [])
        retry = await self._sync({"movie:550": self._resolver(3)}, result.baseline)
        self.assertEqual(retry.added, 1)

    async def test_season_items_are_ignored(self) -> None:
        async with self.Session() as db:
            db.add(WatchlistItem(user_id=1, media_id=2, season_number=1))
            await db.commit()
        self.assertEqual(await self._keys(), set())

    async def test_add_unmaterialized_episode_by_show_and_number(self) -> None:
        from models.show import Show

        async with self.Session() as db:
            db.add(Show(id=1, tmdb_id=1399, title="Show"))
            await db.commit()
            with (
                patch("routers.media.get_user_tmdb_key", AsyncMock(return_value=None)),
                patch("core.tmdb.get_season", AsyncMock(return_value={
                    "episodes": [{"id": 55, "episode_number": 2, "name": "Episode"}],
                })),
                patch("routers.lists._push_watchlist_item", AsyncMock()),
            ):
                added = await watchlist_router.add_watchlist_entry(
                    watchlist_router.WatchlistItemAdd(
                        media_type=MediaType.episode, tmdb_id=55, show_tmdb_id=1399,
                        episode_season=1, episode_number=2,
                    ), db, SimpleNamespace(id=1),
                )
            item = await db.get(WatchlistItem, added["id"])
            episode = await db.get(Media, item.media_id)
            self.assertEqual((episode.tmdb_id, episode.show_id, episode.season_number, episode.episode_number),
                             (55, 1, 1, 2))
            self.assertEqual(await load_watchlist_keys(db, 1), {})

    async def test_seasons_and_whole_show_are_distinct_and_can_be_reordered(self) -> None:
        user = SimpleNamespace(id=1)
        async with self.Session() as db:
            with patch("routers.lists._push_watchlist_item", AsyncMock()):
                whole = await watchlist_router.add_watchlist_entry(
                    watchlist_router.WatchlistItemAdd(media_type=MediaType.series, media_id=2), db, user,
                )
                season = await watchlist_router.add_watchlist_entry(
                    watchlist_router.WatchlistItemAdd(media_type=MediaType.series, media_id=2, season_number=1), db, user,
                )
                with self.assertRaises(HTTPException):
                    await watchlist_router.add_watchlist_entry(
                        watchlist_router.WatchlistItemAdd(media_type=MediaType.series, media_id=2, season_number=1), db, user,
                    )
                with self.assertRaises(HTTPException):
                    await watchlist_router.reorder_watchlist(
                        watchlist_router.WatchlistReorder(item_ids=[season["id"]]), db, user,
                    )
                await watchlist_router.reorder_watchlist(
                    watchlist_router.WatchlistReorder(item_ids=[season["id"], whole["id"]]), db, user,
                )
                rows = (await db.execute(select(WatchlistItem).order_by(WatchlistItem.sort_order))).scalars().all()
                self.assertEqual([row.id for row in rows], [season["id"], whole["id"]])
                with self.assertRaises(HTTPException):
                    await watchlist_router.remove_watchlist_entry(season["id"], db, SimpleNamespace(id=2))
                await watchlist_router.remove_watchlist_entry(season["id"], db, user)
                self.assertEqual(await load_watchlist_keys(db, 1), {"show:1399": (2, "t1399")})

    async def test_export_and_import_preserve_seasons_episodes_and_order(self) -> None:
        from core.data_export import build_lists
        from core.scrob_import import ScrobImportData, apply_scrob_import
        from models.show import Show
        from models.users import User

        async with self.Session() as db:
            db.add_all([
                User(id=2, email="b@test.local", username="b", api_key="key-b", password_hash="x"),
                Show(id=1, tmdb_id=1399, title="Show"),
                Media(id=4, media_type=MediaType.episode, tmdb_id=55, title="Episode",
                      show_id=1, season_number=1, episode_number=2),
                WatchlistItem(user_id=1, media_id=2, season_number=1, sort_order=1),
                WatchlistItem(user_id=1, media_id=4, sort_order=2),
                WatchlistItem(user_id=1, media_id=1, sort_order=3),
            ])
            await db.commit()
            with patch("routers.watchlist.enrich_with_state", AsyncMock()):
                response = await watchlist_router.get_watchlist(db, SimpleNamespace(id=1))
            self.assertEqual([entry["media"]["type"] for entry in response["items"]],
                             [MediaType.series, MediaType.episode, MediaType.movie])
            self.assertEqual(response["items"][0]["media"]["season_number"], 1)
            self.assertEqual(response["items"][1]["media"]["show_tmdb_id"], 1399)
            self.assertEqual(len(response["shows"]), 0)
            exported, _, _ = await build_lists(db, 1)
            self.assertEqual([entry["type"] for entry in exported], ["season", "episode", "movie"])
            with patch("routers.sync._raise_if_cancelled", AsyncMock()):
                stats = await apply_scrob_import(
                    db, 0, 2, ScrobImportData(watchlist=exported), None,
                    include_watched=False, include_ratings=False, include_collection=False,
                    include_lists=True, include_comments=False, include_api_keys=False,
                    include_media_connections=False, include_scrobble_connections=False, include_connections=False,
                )
            self.assertEqual(stats["errors"], 0)
            restored, _, _ = await build_lists(db, 2)
            self.assertEqual([entry["type"] for entry in restored], ["season", "episode", "movie"])
            self.assertEqual(restored[0]["season"]["number"], 1)
            self.assertEqual(restored[1]["episode"]["number"], 2)


class KeyHelperTests(unittest.TestCase):
    def test_key_round_trip(self) -> None:
        key = native_watchlist.key_for_media(MediaType.series, 1399)
        self.assertEqual(key, "show:1399")
        self.assertEqual(native_watchlist.split_key(key), ("show", 1399))

    def test_episodes_and_missing_ids_have_no_key(self) -> None:
        self.assertIsNone(native_watchlist.key_for_media(MediaType.episode, 1))
        self.assertIsNone(native_watchlist.key_for_media(MediaType.movie, None))


@unittest.skipUnless(os.environ.get("TEST_DATABASE_URL"), "TEST_DATABASE_URL required for migration test")
class WatchlistMigrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_merge_preserves_items_order_and_existing_alert_identity(self):
        engine = create_async_engine(os.environ["TEST_DATABASE_URL"])
        self.addAsyncCleanup(engine.dispose)
        async with engine.connect() as connection:
            schema = "watchlist_test_" + uuid.uuid4().hex
            await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
            await connection.execute(text(f'SET LOCAL search_path TO "{schema}", public'))
            for statement in (
                "CREATE TABLE media (id integer primary key, media_type text not null)",
                "CREATE TABLE lists (id integer primary key, user_id integer, is_watchlist boolean)",
                "CREATE TABLE list_items (id integer primary key, list_id integer REFERENCES lists(id) ON DELETE CASCADE, media_id integer, season_number integer, sort_order integer, added_at timestamp, notes text)",
                "CREATE TABLE watchlist_items (id serial primary key, user_id integer, media_id integer, added_at timestamp, note text, CONSTRAINT uq_watchlist_user_media UNIQUE (user_id, media_id))",
                "CREATE TABLE user_settings (user_id integer primary key, trakt_watchlist_synced_keys jsonb, mdblist_watchlist_synced_keys jsonb, simkl_watchlist_synced_keys jsonb)",
                "CREATE TABLE media_server_connections (id integer primary key, plex_watchlist_synced_keys jsonb)",
                "INSERT INTO media VALUES (1, 'movie'), (2, 'series'), (3, 'episode'), (4, 'person'), (5, 'movie')",
                "INSERT INTO lists VALUES (1, 1, true), (2, 1, false)",
                "INSERT INTO list_items VALUES (1, 1, 2, 1, 0, '2020-01-01', NULL), (2, 1, 1, NULL, 1, '2020-01-02', NULL), (3, 1, 3, NULL, 2, '2020-01-03', NULL), (4, 1, 4, NULL, 3, '2020-01-04', NULL), (5, 2, 5, NULL, 0, '2020-01-01', NULL)",
                "INSERT INTO watchlist_items (id, user_id, media_id, added_at) VALUES (10, 1, 1, '2022-01-01'), (11, 1, 5, '2022-01-02')",
                "SELECT setval(pg_get_serial_sequence('watchlist_items', 'id'), 11)",
                "INSERT INTO user_settings VALUES (1, '[\"movie:1\"]', '[\"movie:1\"]', '[\"movie:1\"]')",
                "INSERT INTO media_server_connections VALUES (1, '[\"movie:1\"]')",
            ):
                await connection.execute(text(statement))
            migration = importlib.import_module("migrations.versions.watchlist_merge")

            def upgrade(sync_connection):
                with Operations.context(MigrationContext.configure(sync_connection)):
                    migration.upgrade()

            await connection.run_sync(upgrade)
            rows = (await connection.execute(text(
                "SELECT id, media_id, season_number FROM watchlist_items ORDER BY sort_order"
            ))).all()
            self.assertEqual([(media, season) for _, media, season in rows], [(2, 1), (1, None), (3, None), (5, None)])
            self.assertEqual(rows[1][0], 10)
            self.assertEqual(await connection.scalar(text("SELECT count(*) FROM lists")), 1)
            self.assertEqual(await connection.scalar(text("SELECT count(*) FROM list_items")), 1)
            self.assertIsNone(await connection.scalar(text("SELECT trakt_watchlist_synced_keys FROM user_settings")))
            self.assertIsNone(await connection.scalar(text("SELECT plex_watchlist_synced_keys FROM media_server_connections")))
            await connection.rollback()


if __name__ == "__main__":
    unittest.main()
