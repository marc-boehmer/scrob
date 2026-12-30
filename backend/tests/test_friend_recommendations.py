import os
import unittest
from unittest.mock import AsyncMock, patch
from fastapi import HTTPException

os.environ.setdefault("SECRET_KEY", "test-secret-key-that-is-at-least-32-bytes-long")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test")

from sqlalchemy import event, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.pool import StaticPool

import models
from core.friend_recommendations import remove_for_manual_watch
from models.base import Base, MediaType
from models.events import WatchEvent
from models.friendship import Friendship
from models.lists import List, ListItem, ListRecommendation
from models.media import Media
from models.notification import Notification
from models.playback_session import PlaybackSession
from models.show import Show
from models.users import User
from routers import history, lists, notifications
from schemas import WatchEventCreate


@compiles(JSONB, "sqlite")
def _jsonb_as_json(type_, compiler, **kw):
    return "JSON"


class FriendRecommendationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        postgres_url = os.environ.get("FRIEND_RECOMMENDATIONS_TEST_DATABASE_URL")
        if postgres_url:
            self.engine = create_async_engine(postgres_url)
        else:
            self.engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
            @event.listens_for(self.engine.sync_engine, "connect")
            def enable_foreign_keys(connection, _):
                connection.execute("PRAGMA foreign_keys=ON")
            async with self.engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
        self.addAsyncCleanup(self.engine.dispose)
        self.connection = await self.engine.connect()
        self.addAsyncCleanup(self.connection.close)
        transaction = await self.connection.begin()
        self.addAsyncCleanup(transaction.rollback)
        self.session = async_sessionmaker(
            self.connection, expire_on_commit=False, join_transaction_mode="create_savepoint",
        )()
        self.addAsyncCleanup(self.session.close)
        self.users = [User(id=i, username=f"user{i}", email=f"{i}@example.test", api_key=f"key{i}") for i in (1, 2, 3)]
        self.movie = Media(id=1, media_type=MediaType.movie, tmdb_id=100, title="Movie")
        self.show = Show(id=1, tmdb_id=200, tvdb_id=300, title="Show")
        self.series = Media(id=2, media_type=MediaType.series, tmdb_id=200, tvdb_id=300, title="Show")
        self.episode = Media(id=3, media_type=MediaType.episode, show_id=1, title="Episode", season_number=1, episode_number=1)
        self.session.add_all(self.users + [self.movie, self.show, self.series, self.episode])
        await self.session.flush()
        self.session.add_all([
            Friendship(requester_id=1, addressee_id=2, status="accepted"),
            Friendship(requester_id=3, addressee_id=2, status="accepted"),
        ])
        await self.session.commit()

    async def share(self, sender, media_type="movie", tmdb_id=100):
        request = notifications.MediaShareRequest(
            recipient_ids=[2], media_type=media_type, tmdb_id=tmdb_id, title="Title", recommend=True,
        )
        with patch("routers.notifications.email_friend_media_share", AsyncMock()):
            return await notifications.share_media(request, sender, self.session)

    async def test_notification_friend_actions_require_owned_pending_incoming_request(self):
        friendship = (await self.session.execute(select(Friendship).where(
            Friendship.requester_id == 1, Friendship.addressee_id == 2,
        ))).scalar_one()
        friendship.status = "pending"
        note = Notification(user_id=2, actor_id=1, type="friend_request")
        self.session.add(note)
        await self.session.commit()
        for action in (notifications.accept_notification_friend_request, notifications.decline_notification_friend_request):
            with self.assertRaises(HTTPException) as raised:
                await action(note.id, self.users[2], self.session)
            self.assertEqual(raised.exception.status_code, 404)
        result = await notifications.accept_notification_friend_request(note.id, self.users[1], self.session)
        self.assertEqual(result["status"], "friends")
        await self.session.refresh(friendship)
        self.assertEqual(friendship.status, "accepted")
        self.assertIsNone(await self.session.get(Notification, note.id))

    async def test_decline_request_never_unfriends_or_removes_outgoing_request(self):
        friendship = (await self.session.execute(select(Friendship).where(
            Friendship.requester_id == 1, Friendship.addressee_id == 2,
        ))).scalar_one()
        stale = Notification(user_id=2, actor_id=1, type="friend_request")
        outgoing = Notification(user_id=1, actor_id=2, type="friend_request")
        self.session.add_all([stale, outgoing])
        await self.session.commit()
        for action in (notifications.accept_notification_friend_request, notifications.decline_notification_friend_request):
            with self.assertRaises(HTTPException):
                await action(stale.id, self.users[1], self.session)
        await self.session.refresh(friendship)
        self.assertEqual(friendship.status, "accepted")
        friendship.status = "pending"
        await self.session.commit()
        with self.assertRaises(HTTPException):
            await notifications.decline_notification_friend_request(outgoing.id, self.users[0], self.session)
        result = await notifications.decline_notification_friend_request(stale.id, self.users[1], self.session)
        self.assertEqual(result["status"], "none")
        self.assertIsNone(await self.session.get(Friendship, friendship.id))
        with self.assertRaises(HTTPException):
            await notifications.decline_notification_friend_request(stale.id, self.users[1], self.session)

    async def test_friend_action_rejects_other_notification_types(self):
        friendship = (await self.session.execute(select(Friendship).where(
            Friendship.requester_id == 1, Friendship.addressee_id == 2,
        ))).scalar_one()
        friendship.status = "pending"
        note = Notification(user_id=2, actor_id=1, type="friend_rewatch")
        self.session.add(note)
        await self.session.commit()
        with self.assertRaises(HTTPException):
            await notifications.accept_notification_friend_request(note.id, self.users[1], self.session)
        await self.session.refresh(friendship)
        self.assertEqual(friendship.status, "pending")

    async def test_unwatched_recommendations_merge_friends_and_keep_separate_lists(self):
        await self.share(self.users[0])
        await self.share(self.users[2])
        await self.share(self.users[0], "series", 200)
        found = (await self.session.execute(select(List).order_by(List.id))).scalars().all()
        self.assertEqual([lst.recommendation_type for lst in found], ["movie", "series"])
        self.assertTrue(all(lst.privacy_level.value == "private" for lst in found))
        items = (await self.session.execute(select(ListItem).order_by(ListItem.id))).scalars().all()
        self.assertEqual(len(items), 2)
        actors = (await self.session.execute(select(ListRecommendation.user_id).where(
            ListRecommendation.item_id == items[0].id,
        ).order_by(ListRecommendation.user_id))).scalars().all()
        self.assertEqual(actors, [1, 3])
        notes = (await self.session.execute(select(Notification))).scalars().all()
        self.assertEqual([n.type for n in notes], ["friend_recommendation"] * 3)
        with patch("routers.lists.enrich_with_state", AsyncMock()), \
             patch("routers.lists.get_user_metadata_language", AsyncMock(return_value=None)):
            detail = await lists.get_list(found[0].id, self.session, self.users[1])
        self.assertEqual({p["display_name"] for p in detail["items"][0]["recommended_by"]}, {"user1", "user3"})

    async def test_watched_recommendation_requires_acceptance_and_manual_watch_removes_it(self):
        self.session.add(WatchEvent(user_id=2, media_id=1, completed=True))
        await self.session.commit()
        await self.share(self.users[0])
        self.assertEqual((await self.session.execute(select(List))).scalars().all(), [])
        note = (await self.session.execute(select(Notification))).scalar_one()
        self.assertEqual(note.type, "friend_rewatch")
        result = await notifications.accept_rewatch_recommendation(note.id, self.users[1], self.session)
        self.assertIsNotNone(result["list_id"])
        with patch("routers.history.find_duplicate_watch_event", AsyncMock(return_value=None)), \
             patch("routers.history.get_dedup_window_minutes", AsyncMock(return_value=0)), \
             patch("routers.history.record_rewatch_progress", AsyncMock()), \
             patch("routers.history._push_watch_state", AsyncMock()):
            await history.mark_as_watched(
                WatchEventCreate(media_id=1, media_type="movie"),
                self.session, self.users[1],
            )
        self.assertEqual((await self.session.execute(select(ListItem))).scalars().all(), [])
        self.assertEqual((await self.session.execute(select(ListRecommendation))).scalars().all(), [])

    async def test_show_episode_removes_recommendation_but_imported_watch_does_not(self):
        await self.share(self.users[0], "series", 200)
        self.session.add(WatchEvent(user_id=2, media_id=3, completed=True, source="plex"))
        await self.session.commit()
        self.assertEqual(len((await self.session.execute(select(ListItem))).scalars().all()), 1)
        await remove_for_manual_watch(self.session, 2, [3])
        await self.session.commit()
        self.assertEqual((await self.session.execute(select(ListItem))).scalars().all(), [])

    async def test_previously_watched_show_prompts_only_recipient(self):
        self.session.add(WatchEvent(user_id=2, media_id=3, completed=True))
        await self.session.commit()
        await self.share(self.users[0], "series", 200)
        note = (await self.session.execute(select(Notification))).scalar_one()
        self.assertEqual(note.type, "friend_rewatch")
        with self.assertRaises(HTTPException) as raised:
            await notifications.accept_rewatch_recommendation(note.id, self.users[2], self.session)
        self.assertEqual(raised.exception.status_code, 404)
        self.assertEqual((await self.session.execute(select(List))).scalars().all(), [])
        await notifications.accept_rewatch_recommendation(note.id, self.users[1], self.session)
        self.assertEqual(len((await self.session.execute(select(ListItem))).scalars().all()), 1)

    async def test_dismissed_title_can_be_recommended_again(self):
        await self.share(self.users[0])
        item = (await self.session.execute(select(ListItem))).scalar_one()
        await lists.remove_list_item(item.list_id, item.id, self.session, self.users[1])
        self.assertEqual((await self.session.execute(select(ListItem))).scalars().all(), [])
        await self.share(self.users[0])
        self.assertEqual(len((await self.session.execute(select(ListItem))).scalars().all()), 1)

    async def test_declining_rewatch_discards_only_the_owned_prompt(self):
        self.session.add(WatchEvent(user_id=2, media_id=1, completed=True))
        await self.session.commit()
        await self.share(self.users[0])
        note = (await self.session.execute(select(Notification))).scalar_one()
        with self.assertRaises(HTTPException):
            await notifications.decline_rewatch_recommendation(note.id, self.users[2], self.session)
        await notifications.decline_rewatch_recommendation(note.id, self.users[1], self.session)
        self.assertEqual((await self.session.execute(select(Notification))).scalars().all(), [])
        self.assertEqual((await self.session.execute(select(List))).scalars().all(), [])

    async def test_another_friend_is_added_to_an_accepted_rewatch(self):
        self.session.add(WatchEvent(user_id=2, media_id=1, completed=True))
        await self.session.commit()
        await self.share(self.users[0])
        note = (await self.session.execute(select(Notification))).scalar_one()
        await notifications.accept_rewatch_recommendation(note.id, self.users[1], self.session)
        await self.share(self.users[2])
        actors = (await self.session.execute(select(ListRecommendation.user_id).order_by(
            ListRecommendation.user_id,
        ))).scalars().all()
        self.assertEqual(actors, [1, 3])
        notes = (await self.session.execute(select(Notification).order_by(Notification.id))).scalars().all()
        self.assertEqual([note.type for note in notes], ["friend_recommendation", "friend_recommendation"])

    async def test_accepting_rewatch_includes_other_pending_friends(self):
        self.session.add(WatchEvent(user_id=2, media_id=1, completed=True))
        await self.session.commit()
        await self.share(self.users[0])
        await self.share(self.users[2])
        notes = (await self.session.execute(select(Notification).order_by(Notification.id))).scalars().all()
        self.assertEqual([note.type for note in notes], ["friend_rewatch", "friend_rewatch"])
        await notifications.accept_rewatch_recommendation(notes[0].id, self.users[1], self.session)
        actors = (await self.session.execute(select(ListRecommendation.user_id).order_by(
            ListRecommendation.user_id,
        ))).scalars().all()
        self.assertEqual(actors, [1, 3])
        self.assertEqual([note.type for note in notes], ["friend_recommendation", "friend_recommendation"])

    async def test_completing_manual_session_removes_recommendation(self):
        await self.share(self.users[0])
        self.session.add(PlaybackSession(user_id=2, media_id=1, session_key="manual-test", source="manual"))
        await self.session.commit()
        with patch("routers.history.find_duplicate_watch_event", AsyncMock(return_value=None)), \
             patch("routers.history.get_dedup_window_minutes", AsyncMock(return_value=0)), \
             patch("routers.history.record_rewatch_progress", AsyncMock()), \
             patch("routers.history._push_watch_state", AsyncMock()):
            await history.complete_manual_session("manual-test", self.session, self.users[1])
        self.assertEqual((await self.session.execute(select(ListItem))).scalars().all(), [])
