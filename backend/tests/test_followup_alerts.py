import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch
from types import SimpleNamespace

from fastapi import HTTPException

os.environ.setdefault("SECRET_KEY", "test-secret")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://localhost/test")

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from core.followup_alerts import _followups, followup_message, send_followup_alerts
from core.person_alerts import send_person_alerts
from core.sequel_prompts import next_movie, send_sequel_prompts
from models.base import Base, MediaType
from models.events import WatchEvent
from models.followup_alert import FollowupAlert, FollowupScan
from models.global_settings import GlobalSettings
from models.lists import List, ListItem
from models.media import Media
from models.notification import Notification
from models.person_follow import PersonFollow, PersonMovieState
from models.release_announcement import ReleaseAnnouncement
from models.show import Show
from models.users import User, UserSettings
from models.watchlist import WatchlistItem
from routers.notifications import accept_sequel_prompt, dismiss_sequel_prompt, list_notifications
from routers.person_follows import follow_person, unfollow_person
from routers.watchlist import WatchlistToggleRequest, toggle_watchlist


@compiles(JSONB, "sqlite")
def _sqlite_jsonb(_type, _compiler, **_kw):
    return "JSON"


class FollowupTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        push = patch("routers.lists._push_watchlist_item", AsyncMock())
        push.start()
        self.addCleanup(push.stop)
        self.engine = create_async_engine("sqlite+aiosqlite://")
        tables = [
            User, UserSettings, Show, Media, WatchEvent, List, ListItem, WatchlistItem,
            GlobalSettings, ReleaseAnnouncement, Notification, FollowupAlert, FollowupScan,
            PersonFollow, PersonMovieState,
        ]
        async with self.engine.begin() as conn:
            await conn.run_sync(lambda sync: Base.metadata.create_all(sync, tables=[m.__table__ for m in tables]))
        self.session = async_sessionmaker(self.engine, expire_on_commit=False)()
        self.today = datetime.now(timezone.utc).date()
        user = User(id=1, email="a@example.com", username="a", api_key="key", email_confirmed=True)
        settings = UserSettings(
            user_id=1, tmdb_api_key="test-key", email_watchlist_release_dates=True,
            next_up_hidden_shows=[], next_up_hidden_collections=[], next_up_home_hidden_shows=[],
            dropped_shows=[], dropped_movies=[],
        )
        show = Show(id=1, tmdb_id=100, title="Example show")
        episode = Media(id=1, media_type=MediaType.episode, title="Episode", show_id=1)
        movie = Media(id=2, media_type=MediaType.movie, title="Original", tmdb_id=200)
        show_media = Media(id=4, media_type=MediaType.series, title="Example show", tmdb_id=100)
        watchlist = List(id=1, user_id=1, name="Watchlist", is_watchlist=True)
        self.session.add_all([
            user, settings, show, episode, movie, show_media, watchlist,
            WatchEvent(user_id=1, media_id=1, completed=True),
            WatchEvent(user_id=1, media_id=2, completed=True),
            ListItem(list_id=1, media_id=2), ListItem(list_id=1, media_id=4),
        ])
        await self.session.commit()

    async def asyncTearDown(self):
        await self.session.close()
        await self.engine.dispose()

    async def test_announcements_releases_and_deduplication(self):
        tomorrow = (self.today + timedelta(days=1)).isoformat()
        yesterday = (self.today - timedelta(days=1)).isoformat()
        show = {"seasons": [
            {"season_number": 0, "air_date": None},
            {"season_number": 1, "air_date": yesterday},
            {"season_number": 2, "air_date": yesterday},
            {"season_number": 3, "air_date": tomorrow},
            {"season_number": 4, "air_date": None},
        ]}
        collection = {"parts": [
            {"id": 200, "title": "Original", "release_date": yesterday},
            {"id": 201, "title": "Sequel", "release_date": tomorrow},
            {"id": 202, "title": "Old film", "release_date": yesterday},
        ]}
        with patch("core.tmdb.get_show_light", AsyncMock(return_value=show)), \
             patch("core.tmdb.get_movie_light", AsyncMock(return_value={"belongs_to_collection": {"id": 2}})), \
             patch("core.tmdb.get_collection", AsyncMock(return_value=collection)), \
             patch("core.email.email_enabled", return_value=True), \
             patch("core.email.send_followup_alert_email", new_callable=AsyncMock) as mail:
            self.assertEqual(await send_followup_alerts(self.session, self.today), 3)
            self.assertEqual(await send_followup_alerts(self.session, self.today), 0)
            self.assertEqual(await send_followup_alerts(self.session, self.today + timedelta(days=1)), 2)
            self.assertEqual(await send_followup_alerts(self.session, self.today + timedelta(days=1)), 0)
            self.assertEqual(mail.await_count, 5)
        notes = (await self.session.execute(select(Notification).order_by(Notification.id))).scalars().all()
        self.assertEqual(len(notes), 5)
        phases = [json.loads(note.shared_comment)["phase"] for note in notes]
        self.assertEqual(phases.count("announced"), 3)
        self.assertEqual(phases.count("released"), 2)
        self.assertTrue(all(note.type == "followup_alert" and note.actor_id is None for note in notes))
        self.assertEqual(sum(note.shared_media_link == "/movie/201" for note in notes), 2)
        self.assertIn(tomorrow, notes[0].shared_comment)

    async def test_opt_out_and_failed_fetch_do_not_advance_scan(self):
        settings = (await self.session.execute(select(UserSettings))).scalar_one()
        settings.email_watchlist_release_dates = False
        await self.session.commit()
        with patch("core.tmdb.get_show_light", AsyncMock()) as fetch:
            self.assertEqual(await send_followup_alerts(self.session, self.today), 0)
            fetch.assert_not_awaited()
        settings.email_watchlist_release_dates = True
        await self.session.commit()
        with patch("core.tmdb.get_show_light", AsyncMock(side_effect=RuntimeError("unavailable"))), \
             patch("core.tmdb.get_movie_light", AsyncMock(side_effect=RuntimeError("unavailable"))):
            self.assertEqual(await send_followup_alerts(self.session, self.today), 0)
        self.assertEqual((await self.session.execute(select(FollowupScan))).scalars().all(), [])

    async def test_new_source_does_not_hide_release_for_existing_source(self):
        self.session.add_all([
            Media(id=3, media_type=MediaType.movie, title="Another", tmdb_id=100),
            WatchlistItem(user_id=1, media_id=3),
            FollowupScan(
                user_id=1, media_type="movie", tmdb_id=200,
                checked_at=datetime.combine(self.today - timedelta(days=2), datetime.min.time()),
            ),
        ])
        await self.session.commit()
        collection = {"parts": [
            {"id": 100, "title": "Another", "release_date": "2020-01-01"},
            {"id": 200, "title": "Original", "release_date": "2020-01-01"},
            {"id": 201, "title": "Sequel", "release_date": (self.today - timedelta(days=1)).isoformat()},
        ]}
        with patch("core.tmdb.get_show_light", AsyncMock(return_value={"seasons": []})), \
             patch("core.tmdb.get_movie_light", AsyncMock(return_value={"belongs_to_collection": {"id": 2}})), \
             patch("core.tmdb.get_collection", AsyncMock(return_value=collection)), \
             patch("core.email.email_enabled", return_value=False):
            self.assertEqual(await send_followup_alerts(self.session, self.today), 1)
        notes = (await self.session.execute(select(Notification))).scalars().all()
        self.assertEqual(notes[0].shared_media_link, "/movie/201")
        self.assertEqual(json.loads(notes[0].shared_comment)["phase"], "released")

    async def test_bell_localizes_saved_notification(self):
        settings = (await self.session.execute(select(UserSettings))).scalar_one()
        settings.ui_language = "de"
        self.session.add(Notification(
            user_id=1, type="followup_alert", shared_media_title="Example show",
            shared_media_link="/show/100/season/3",
            shared_comment=json.dumps({"kind": "season", "phase": "announced", "number": 3, "source": "Example show"}),
        ))
        await self.session.commit()
        response = await list_notifications(SimpleNamespace(id=1), self.session)
        self.assertEqual(response["notifications"][0]["comment"], "Staffel 3 wurde angekündigt")
        self.assertEqual(response["notifications"][0]["media"]["link"], "/show/100/season/3")

    def test_invalid_dates_are_not_treated_as_announcements(self):
        result = _followups("series", 100, "Show", {"seasons": [
            {"season_number": 2, "air_date": "2026"},
            {"season_number": 3, "air_date": None},
        ]}, None)
        self.assertEqual([item.number for item in result], [3])
        self.assertEqual(
            followup_message("season", "released", 3, "Show", "de"),
            "Staffel 3 ist erschienen",
        )

    async def test_follow_person_snapshots_cast_and_crew_then_alerts_for_new_movies_and_releases(self):
        tomorrow = (self.today + timedelta(days=1)).isoformat()
        existing = {"id": 10, "name": "Filmmaker", "combined_credits": {
            "cast": [
                {"id": 21, "title": "Upcoming", "media_type": "movie", "release_date": tomorrow},
                {"id": 25, "title": "Bad date", "media_type": "movie", "release_date": "2026"},
                {"id": 26, "media_type": "movie", "release_date": ""},
            ],
            "crew": [{"id": 21, "title": "Upcoming", "media_type": "movie", "release_date": tomorrow}],
        }}
        updated = {"id": 10, "name": "Filmmaker", "combined_credits": {
            "cast": [
                existing["combined_credits"]["cast"][0],
                {"id": 25, "title": "Bad date", "media_type": "movie", "release_date": tomorrow},
                {"id": 26, "title": "Untitled", "media_type": "movie", "release_date": ""},
            ],
            "crew": existing["combined_credits"]["crew"] + [
                {"id": 22, "title": "New", "media_type": "movie", "release_date": tomorrow},
                {"id": 23, "title": "Old", "media_type": "movie", "release_date": "2020-01-01"},
                {"id": 24, "name": "TV", "media_type": "tv"},
            ],
        }}
        user = SimpleNamespace(id=1)
        with patch("core.tmdb.get_person", AsyncMock(return_value=existing)):
            self.assertEqual(await follow_person(10, user, self.session), {"following": True})
            self.assertEqual(await follow_person(10, user, self.session), {"following": True})
        with patch("core.tmdb.get_person", AsyncMock(return_value=updated)), \
             patch("core.email.email_enabled", return_value=False):
            self.assertEqual(await send_person_alerts(self.session, self.today), 1)
            self.assertEqual(await send_person_alerts(self.session, self.today), 0)
            self.assertEqual(await send_person_alerts(self.session, self.today + timedelta(days=1)), 3)
            self.assertEqual(await send_person_alerts(self.session, self.today + timedelta(days=1)), 0)
        notes = (await self.session.execute(select(Notification).order_by(Notification.id))).scalars().all()
        self.assertEqual([n.shared_media_link for n in notes], ["/movie/22", "/movie/21", "/movie/25", "/movie/22"])
        self.assertEqual([json.loads(n.shared_comment)["phase"] for n in notes], ["announced", "released", "released", "released"])
        response = await list_notifications(user, self.session)
        self.assertIn("Filmmaker", response["notifications"][0]["comment"])
        await unfollow_person(10, user, self.session)
        self.assertEqual((await self.session.execute(select(PersonFollow))).scalars().all(), [])

    async def test_follow_person_requires_complete_credits_and_retries_failed_scan(self):
        user = SimpleNamespace(id=1)
        with patch("core.tmdb.get_person", AsyncMock(return_value={"name": "Filmmaker"})):
            with self.assertRaises(HTTPException) as error:
                await follow_person(10, user, self.session)
            self.assertEqual(error.exception.status_code, 502)
        self.assertEqual((await self.session.execute(select(PersonFollow))).scalars().all(), [])
        baseline = {"name": "Filmmaker", "combined_credits": {"cast": [], "crew": []}}
        with patch("core.tmdb.get_person", AsyncMock(return_value=baseline)):
            await follow_person(10, user, self.session)
        with patch("core.tmdb.get_person", AsyncMock(side_effect=RuntimeError("offline"))):
            self.assertEqual(await send_person_alerts(self.session, self.today), 0)
        self.assertEqual((await self.session.execute(select(PersonMovieState))).scalars().all(), [])
        settings = (await self.session.execute(select(UserSettings))).scalar_one()
        settings.email_watchlist_release_dates = False
        await self.session.commit()
        with patch("core.tmdb.get_person", AsyncMock()) as fetch:
            self.assertEqual(await send_person_alerts(self.session, self.today), 0)
            fetch.assert_not_awaited()

    async def test_sequel_suggestion_is_actionable_and_not_duplicated(self):
        event = (await self.session.execute(select(WatchEvent).where(WatchEvent.media_id == 2))).scalar_one()
        event.watched_at = datetime.now(timezone.utc).replace(tzinfo=None)
        self.session.add(Media(id=3, media_type=MediaType.movie, title="Sequel", tmdb_id=201))
        await self.session.flush()
        self.session.add(ListItem(list_id=1, media_id=3))
        await self.session.commit()
        collection = {"parts": [
            {"id": 202, "title": "Third", "release_date": "2022-01-01"},
            {"id": 200, "title": "Original", "release_date": "2020-01-01"},
            {"id": 201, "title": "Sequel", "release_date": "2021-01-01"},
        ]}
        with patch("core.tmdb.get_movie_light", AsyncMock(return_value={"belongs_to_collection": {"id": 2}})), \
             patch("core.tmdb.get_collection", AsyncMock(return_value=collection)):
            self.assertEqual(await send_sequel_prompts(self.session), 1)
            self.assertEqual(await send_sequel_prompts(self.session), 0)
        response = await list_notifications(SimpleNamespace(id=1), self.session)
        note = response["notifications"][0]
        self.assertEqual(note["type"], "sequel_prompt")
        self.assertEqual(note["comment"], "Original")
        self.assertEqual(note["media"]["link"], "/movie/201")
        with self.assertRaises(HTTPException) as error:
            await dismiss_sequel_prompt(note["id"], SimpleNamespace(id=2), self.session)
        self.assertEqual(error.exception.status_code, 404)
        await dismiss_sequel_prompt(note["id"], SimpleNamespace(id=1), self.session)
        self.assertEqual((await self.session.execute(select(Notification))).scalars().all(), [])

    async def test_sequel_already_watched_or_watchlisted_is_not_suggested(self):
        event = (await self.session.execute(select(WatchEvent).where(WatchEvent.media_id == 2))).scalar_one()
        event.watched_at = datetime.now(timezone.utc).replace(tzinfo=None)
        self.session.add(Media(id=3, media_type=MediaType.movie, title="Sequel", tmdb_id=201))
        await self.session.flush()
        self.session.add(WatchlistItem(user_id=1, media_id=3))
        await self.session.commit()
        collection = {"parts": [
            {"id": 200, "title": "Original", "release_date": "2020-01-01"},
            {"id": 201, "title": "Sequel", "release_date": "2021-01-01"},
            {"id": 202, "title": "Third", "release_date": "2022-01-01"},
        ]}
        with patch("core.tmdb.get_movie_light", AsyncMock(return_value={"belongs_to_collection": {"id": 2}})), \
             patch("core.tmdb.get_collection", AsyncMock(return_value=collection)):
            self.assertEqual(await send_sequel_prompts(self.session), 0)
            await self.session.delete((await self.session.execute(
                select(WatchlistItem).where(WatchlistItem.media_id == 3)
            )).scalar_one())
            self.session.add(WatchEvent(user_id=1, media_id=3, completed=True))
            event.sequel_prompt_processed = False
            await self.session.commit()
            self.assertEqual(await send_sequel_prompts(self.session), 0)
        self.assertEqual((await self.session.execute(select(Notification))).scalars().all(), [])

    async def test_ensure_watchlist_item_does_not_remove_existing_item(self):
        self.session.add(WatchlistItem(user_id=1, media_id=2))
        await self.session.commit()
        result = await toggle_watchlist(
            WatchlistToggleRequest(media_type=MediaType.movie, tmdb_id=200, ensure=True),
            self.session, SimpleNamespace(id=1),
        )
        self.assertTrue(result["in_watchlist"])
        self.assertIsNotNone((await self.session.execute(select(WatchlistItem))).scalar_one_or_none())

    async def test_accept_sequel_is_owned_and_adds_to_in_app_watchlist(self):
        note = Notification(
            user_id=1, type="sequel_prompt", shared_media_title="Sequel",
            shared_media_link="/movie/201",
        )
        self.session.add(note)
        await self.session.commit()
        with self.assertRaises(HTTPException) as error:
            await accept_sequel_prompt(note.id, SimpleNamespace(id=2), self.session)
        self.assertEqual(error.exception.status_code, 404)
        self.assertEqual((await self.session.execute(select(WatchlistItem))).scalars().all(), [])
        await accept_sequel_prompt(note.id, SimpleNamespace(id=1), self.session)
        item = (await self.session.execute(select(WatchlistItem))).scalar_one()
        media = await self.session.get(Media, item.media_id)
        self.assertEqual((media.tmdb_id, media.title), (201, "Sequel"))
        self.assertIsNone(await self.session.get(Notification, note.id))

    async def test_accept_sequel_leaves_existing_watchlist_item(self):
        self.session.add_all([
            WatchlistItem(user_id=1, media_id=2),
            Notification(user_id=1, type="sequel_prompt", shared_media_title="Original", shared_media_link="/movie/200"),
        ])
        await self.session.commit()
        note = (await self.session.execute(select(Notification))).scalar_one()
        await accept_sequel_prompt(note.id, SimpleNamespace(id=1), self.session)
        self.assertEqual(len((await self.session.execute(select(WatchlistItem))).scalars().all()), 1)

    async def test_accept_sequel_rejects_invalid_link(self):
        note = Notification(user_id=1, type="sequel_prompt", shared_media_title="Bad", shared_media_link="/show/201")
        self.session.add(note)
        await self.session.commit()
        with self.assertRaises(HTTPException) as error:
            await accept_sequel_prompt(note.id, SimpleNamespace(id=1), self.session)
        self.assertEqual(error.exception.status_code, 400)
        self.assertIsNotNone(await self.session.get(Notification, note.id))

    async def test_sequel_fetch_failure_is_retried_and_old_imports_ignored(self):
        event = (await self.session.execute(select(WatchEvent).where(WatchEvent.media_id == 2))).scalar_one()
        event.watched_at = datetime.now(timezone.utc).replace(tzinfo=None)
        await self.session.commit()
        with patch("core.tmdb.get_movie_light", AsyncMock(side_effect=RuntimeError("offline"))):
            self.assertEqual(await send_sequel_prompts(self.session), 0)
            self.assertFalse(event.sequel_prompt_processed)
        event.watched_at -= timedelta(days=5)
        await self.session.commit()
        with patch("core.tmdb.get_movie_light", AsyncMock()) as fetch:
            self.assertEqual(await send_sequel_prompts(self.session), 0)
            fetch.assert_not_awaited()
            self.assertTrue(event.sequel_prompt_processed)

    def test_next_movie_requires_valid_release_dates(self):
        parts = [
            {"id": 1, "title": "First", "release_date": "2020-01-01"},
            {"id": 2, "title": "Unknown", "release_date": ""},
            {"id": 3, "title": "Next", "release_date": "2021-01-01"},
        ]
        self.assertEqual(next_movie(parts, 1)["id"], 3)
        self.assertIsNone(next_movie(parts, 2))
        self.assertIsNone(next_movie(parts, 3))
