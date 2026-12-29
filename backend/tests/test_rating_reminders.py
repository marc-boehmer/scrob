import os
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace

os.environ.setdefault("SECRET_KEY", "test-secret")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://localhost/test")

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from core.rating_reminders import send_rating_reminders
from models.base import Base, MediaType
from models.events import WatchEvent
from models.media import Media
from models.notification import Notification
from models.rating_reminder import RatingReminder
from models.ratings import Rating
from models.release_announcement import ReleaseAnnouncement
from models.show import Show
from models.users import User, UserSettings


@compiles(JSONB, "sqlite")
def _sqlite_jsonb(_type, _compiler, **_kw):
    return "JSON"


class RatingReminderTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite://")
        tables = [User, UserSettings, Show, Media, WatchEvent, Rating, ReleaseAnnouncement, Notification, RatingReminder]
        async with self.engine.begin() as conn:
            await conn.run_sync(lambda sync: Base.metadata.create_all(sync, tables=[m.__table__ for m in tables]))
        self.db = async_sessionmaker(self.engine, expire_on_commit=False)()
        self.now = datetime(2026, 12, 29, 12)
        self.settings = UserSettings(
            user_id=1, rating_reminders=True, rating_reminders_since=self.now - timedelta(days=10),
            next_up_hidden_shows=[], next_up_hidden_collections=[], next_up_home_hidden_shows=[],
            dropped_shows=[], dropped_movies=[],
        )
        self.db.add_all([
            User(id=1, email="a@example.com", username="a", api_key="key"),
            self.settings,
            Media(id=1, media_type=MediaType.movie, title="Movie", tmdb_id=10),
            Show(id=1, title="Show", tmdb_id=20, tmdb_data={"seasons": [
                {"season_number": 0, "episode_count": 1},
                {"season_number": 1, "episode_count": 2},
            ]}),
            Media(id=2, media_type=MediaType.episode, title="One", show_id=1, season_number=1, episode_number=1),
            Media(id=3, media_type=MediaType.episode, title="Two", show_id=1, season_number=1, episode_number=2),
            Media(id=4, media_type=MediaType.series, title="Show", tmdb_id=20),
        ])
        await self.db.commit()

    async def asyncTearDown(self):
        await self.db.close()
        await self.engine.dispose()

    def watch(self, media_id, when, created=None):
        self.db.add(WatchEvent(
            user_id=1, media_id=media_id, completed=True, watched_at=when,
            created_at=created or when,
        ))

    async def test_movie_delay_deduplication_and_deleted_notification(self):
        self.watch(1, self.now - timedelta(hours=23))
        await self.db.commit()
        self.assertEqual(await send_rating_reminders(self.db, self.now), 0)
        self.assertEqual(await send_rating_reminders(self.db, self.now + timedelta(hours=1)), 1)
        note = (await self.db.execute(select(Notification))).scalar_one()
        self.assertEqual((note.type, note.shared_media_link), ("rating_reminder", "/movie/10"))
        from routers.notifications import list_notifications
        response = await list_notifications(SimpleNamespace(id=1), self.db)
        self.assertEqual(response["unread_count"], 1)
        self.assertEqual(response["notifications"][0]["media"]["link"], "/movie/10")
        await self.db.execute(delete(Notification))
        await self.db.commit()
        self.assertEqual(await send_rating_reminders(self.db, self.now + timedelta(days=2)), 0)

    async def test_show_requires_all_episodes_and_waits_for_last(self):
        self.watch(2, self.now - timedelta(days=3))
        await self.db.commit()
        self.assertEqual(await send_rating_reminders(self.db, self.now), 0)
        self.watch(3, self.now - timedelta(hours=1))
        await self.db.commit()
        self.assertEqual(await send_rating_reminders(self.db, self.now), 0)
        self.assertEqual(await send_rating_reminders(self.db, self.now + timedelta(hours=23)), 1)
        note = (await self.db.execute(select(Notification))).scalar_one()
        self.assertEqual(note.shared_media_link, "/show/20")

    async def test_rated_disabled_and_preexisting_watches_are_excluded(self):
        self.watch(1, self.now - timedelta(days=2))
        self.watch(2, self.now - timedelta(days=12), self.now - timedelta(days=1))
        self.watch(3, self.now - timedelta(days=12), self.now - timedelta(days=1))
        self.db.add(Rating(user_id=1, media_id=1, rating=8))
        await self.db.commit()
        self.assertEqual(await send_rating_reminders(self.db, self.now), 0)
        await self.db.execute(delete(Rating))
        self.settings.rating_reminders = False
        await self.db.commit()
        self.assertEqual(await send_rating_reminders(self.db, self.now), 0)
        self.settings.rating_reminders = True
        self.settings.rating_reminders_since = self.now
        await self.db.commit()
        self.assertEqual(await send_rating_reminders(self.db, self.now + timedelta(days=3)), 0)

    async def test_show_rating_prevents_reminder(self):
        self.watch(2, self.now - timedelta(days=3))
        self.watch(3, self.now - timedelta(days=2))
        self.db.add(Rating(user_id=1, media_id=4, rating=7))
        await self.db.commit()
        self.assertEqual(await send_rating_reminders(self.db, self.now), 0)

    async def test_season_rating_does_not_count_as_show_rating(self):
        self.watch(2, self.now - timedelta(days=3))
        self.watch(3, self.now - timedelta(days=2))
        self.db.add(Rating(user_id=1, media_id=4, rating=7, season_number=1))
        await self.db.commit()
        self.assertEqual(await send_rating_reminders(self.db, self.now), 1)

    async def test_future_episodes_do_not_block_completion(self):
        show = await self.db.get(Show, 1)
        show.tmdb_data = {
            "seasons": [{"season_number": 1, "episode_count": 2}],
            "last_episode_to_air": {"season_number": 1, "episode_number": 1, "air_date": "2026-12-01"},
            "next_episode_to_air": {"season_number": 1, "episode_number": 2, "air_date": "2027-01-01"},
        }
        self.watch(2, self.now - timedelta(days=2))
        await self.db.commit()
        self.assertEqual(await send_rating_reminders(self.db, self.now), 1)
