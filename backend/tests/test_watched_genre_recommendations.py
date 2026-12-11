import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

os.environ.setdefault("SECRET_KEY", "test-secret")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://localhost/test")

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session

from models.base import Base, MediaType
from models.events import WatchEvent
from models.media import Media
from models.profile import UserProfileData
from models.show import Show
from models.users import User
from routers import media as media_router


@compiles(JSONB, "sqlite")
def _sqlite_jsonb(_type, _compiler, **_kw):
    return "JSON"


class WatchedGenreQueryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine("sqlite://")
        tables = [User, UserProfileData, Show, Media, WatchEvent]
        Base.metadata.create_all(self.engine, tables=[m.__table__ for m in tables])
        self.session = Session(self.engine)
        self.db = SimpleNamespace(execute=AsyncMock(side_effect=self.session.execute))
        self.session.add_all([
            User(id=1, email="a@example.com", username="a", api_key="key"),
            User(id=2, email="b@example.com", username="b", api_key="key2"),
            Show(id=1, title="Comedy show", tmdb_data={"genres": ["Comedy"]}),
            Media(id=1, title="Drama", media_type=MediaType.movie, tmdb_data={"genres": ["Drama"]}),
            Media(id=2, title="Action", media_type=MediaType.movie, tmdb_data={"genres": ["Action"]}),
            Media(id=3, title="Episode", media_type=MediaType.episode, show_id=1),
            WatchEvent(user_id=1, media_id=1, completed=True),
            WatchEvent(user_id=1, media_id=1, completed=True),
            WatchEvent(user_id=1, media_id=2, completed=False),
            WatchEvent(user_id=2, media_id=2, completed=True),
            WatchEvent(user_id=1, media_id=3, completed=True),
        ])
        self.session.commit()

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    async def test_only_users_completed_watches_determine_genres(self):
        movies = AsyncMock(return_value={"results": [{"id": 101, "title": "Suggestion"}]})
        shows = AsyncMock(return_value={"results": [{"id": 102, "name": "Suggestion"}]})
        with (
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router, "get_user_metadata_language", AsyncMock(return_value=None)),
            patch.object(media_router, "_dropped_tmdb_ids", AsyncMock(return_value=(set(), set()))),
            patch.object(media_router, "_movie_library_ids", AsyncMock(return_value=set())),
            patch.object(media_router, "_show_library_ids", AsyncMock(return_value=set())),
            patch.object(media_router, "enrich_with_state", AsyncMock()),
            patch.object(media_router.tmdb, "discover_movies", movies),
            patch.object(media_router.tmdb, "discover_shows", shows),
        ):
            result = await media_router.watched_genre_recommendations(self.db, SimpleNamespace(id=1))
        self.assertEqual([(section["type"], section["genre"]) for section in result["sections"]], [
            (MediaType.movie, "Drama"), (MediaType.series, "Comedy"),
        ])
        movies.assert_awaited_once_with(genre_id=18, api_key="key", language=None)
        shows.assert_awaited_once_with(genre_id=35, api_key="key", language=None)
