import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from fastapi import HTTPException

os.environ.setdefault("SECRET_KEY", "test-secret")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test")

from models.base import MediaType
from models.episode_order import ShowEpisodePosition
from routers import media as media_router
from routers.media import _attach_episode_order_fields, _resolve_add_overrides, RequestOverrides


class AnonymousCatalogAccessTests(unittest.IsolatedAsyncioTestCase):
    async def test_global_tmdb_key_allows_catalog_access_without_nav_toggle(self):
        settings = SimpleNamespace(enable_logged_out_navigation=False, tmdb_api_key="global-key")
        with patch.object(media_router, "_get_global_settings", new=AsyncMock(return_value=settings)):
            await media_router.require_anon_nav_allowed(AsyncMock())

    async def test_catalog_access_still_requires_global_tmdb_key(self):
        settings = SimpleNamespace(enable_logged_out_navigation=True, tmdb_api_key=None)
        with patch.object(media_router, "_get_global_settings", new=AsyncMock(return_value=settings)):
            with self.assertRaises(HTTPException) as raised:
                await media_router.require_anon_nav_allowed(AsyncMock())
        self.assertEqual(raised.exception.status_code, 401)


class SearchUpcomingSeasonsTests(unittest.IsolatedAsyncioTestCase):
    async def test_tmdb_results_use_live_metadata_and_keep_local_fallback_on_error(self):
        rows = SimpleNamespace(all=lambda: [
            (2, "2000-01-01", "Returning Series", {"seasons": [{"season_number": 3, "air_date": None, "name": "Private metadata"}]})
        ])
        db = SimpleNamespace(execute=AsyncMock(return_value=rows))

        async def fetch(show_id, api_key):
            if show_id == 2:
                raise media_router.tmdb.TMDBUnavailable("unavailable")
            if show_id == 3:
                return {"status": "Planned"}
            return {"first_air_date": "2025-01-01", "status": "Returning Series", "seasons": [{"season_number": 4, "air_date": "2027-01-01", "name": "Extra"}]}

        with (
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router.tmdb, "get_show_light", AsyncMock(side_effect=fetch)) as lookup,
            self.assertLogs(media_router.logger, level="ERROR"),
        ):
            result = await media_router.search_upcoming_seasons(
                ids=[1, 2, 1, 3], provider="tmdb", db=db, current_user=SimpleNamespace(id=7)
            )
        self.assertEqual(lookup.await_count, 3)
        self.assertEqual(result, {
            1: {"first_air_date": "2025-01-01", "status": "Returning Series", "seasons": [{"season_number": 4, "air_date": "2027-01-01"}]},
            2: {"first_air_date": "2000-01-01", "status": "Returning Series", "seasons": [{"season_number": 3, "air_date": None}]},
            3: {"first_air_date": None, "status": "Planned", "seasons": []},
        })

    async def test_no_tmdb_key_uses_local_seasons(self):
        rows = SimpleNamespace(all=lambda: [(1, "2000-01-01", "Returning Series", {"seasons": [{"season_number": 2, "air_date": None}]})])
        db = SimpleNamespace(execute=AsyncMock(return_value=rows))
        with (
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value=None)),
            patch.object(media_router, "check_tmdb_key", return_value=False),
            patch.object(media_router.tmdb, "get_show_light", AsyncMock()) as lookup,
        ):
            result = await media_router.search_upcoming_seasons(
                ids=[1], provider="tmdb", db=db, current_user=SimpleNamespace(id=7)
            )
        lookup.assert_not_awaited()
        self.assertEqual(result, {1: {"first_air_date": "2000-01-01", "status": "Returning Series", "seasons": [{"season_number": 2, "air_date": None}]}})

    async def test_tvdb_results_use_official_seasons(self):
        from core import tvdb
        from routers import shows

        raw = {"firstAired": "2027-01-01", "status": {"name": "Upcoming"}, "seasons": [
            {"number": 2, "type": {"type": "official"}, "premiereDate": "2027-01-01"},
            {"number": 3, "type": {"type": "dvd"}},
        ]}
        with (
            patch.object(shows, "get_user_tvdb_key", AsyncMock(return_value="key")),
            patch.object(tvdb, "get_series", AsyncMock(return_value=raw)),
        ):
            result = await media_router.search_upcoming_seasons(
                ids=[5], provider="tvdb", db=SimpleNamespace(), current_user=SimpleNamespace(id=7)
            )
        self.assertEqual(result, {5: {"first_air_date": "2027-01-01", "status": "Upcoming", "seasons": [{"season_number": 2, "air_date": "2027-01-01"}]}})


class SearchUpcomingSeasonsHttpTests(unittest.TestCase):
    def test_batch_validation_and_json_response(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        app = FastAPI()
        app.include_router(media_router.router, prefix="/media")
        rows = SimpleNamespace(all=lambda: [])
        app.dependency_overrides[media_router.get_db] = lambda: SimpleNamespace(execute=AsyncMock(return_value=rows))
        app.dependency_overrides[media_router.get_optional_user_or_api_key] = lambda: SimpleNamespace(id=7)
        with (
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router.tmdb, "get_show_light", AsyncMock(return_value={
                "seasons": [{"season_number": 2, "air_date": "2027-01-01"}]
            })),
            TestClient(app) as client,
        ):
            response = client.get("/media/search-upcoming-seasons?ids=42")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"42": {"first_air_date": None, "status": None, "seasons": [{"season_number": 2, "air_date": "2027-01-01"}]}})
            self.assertEqual(client.get("/media/search-upcoming-seasons?ids=0").status_code, 422)
            self.assertEqual(client.get("/media/search-upcoming-seasons", params=[("ids", str(i)) for i in range(1, 62)]).status_code, 422)


class SearchUpcomingMoviesTests(unittest.IsolatedAsyncioTestCase):
    async def test_movies_share_collection_lookup_and_get_undated_status(self):
        db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(all=lambda: [])))
        movie_data = {
            1: {"id": 1, "title": "First", "release_date": "2000-01-01", "belongs_to_collection": {"id": 10}},
            2: {"id": 2, "title": "Second", "release_date": "2001-01-01", "belongs_to_collection": {"id": 10}},
            4: {"id": 4, "title": "Planned", "status": "Planned"},
            5: {"id": 5, "title": "Old", "status": "Released"},
            6: {"id": 6, "title": "Upcoming", "status": "In Production"},
        }
        parts = [
            {"id": 1, "title": "First", "release_date": "2000-01-01"},
            {"id": 3, "title": "Future", "release_date": "2999-01-01"},
            {"id": 4, "title": "Planned", "release_date": ""},
            {"id": 5, "title": "Old", "release_date": ""},
        ]
        async def movie(movie_id, api_key):
            return movie_data[movie_id]

        with (
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router.tmdb, "get_movie_light", AsyncMock(side_effect=movie)) as lookup,
            patch.object(media_router.tmdb, "get_collection", AsyncMock(return_value={"parts": parts})) as collection,
        ):
            result = await media_router.search_upcoming_movies(
                ids=[1, 2, 1, 6], db=db, current_user=SimpleNamespace(id=7)
            )
        collection.assert_awaited_once_with(10, api_key="key")
        self.assertEqual(lookup.await_count, 5)
        self.assertEqual(result[1]["parts"][2]["status"], "Planned")
        self.assertEqual(result[2]["parts"][3]["status"], "Released")
        self.assertEqual(result[6]["current"]["status"], "In Production")

    async def test_no_key_uses_local_movie_and_collection_metadata(self):
        rows = [(1, "Local", "2000-01-01", "Released", {"collection": {"parts": [
            {"tmdb_id": 2, "title": "Upcoming", "release_date": "2999-01-01"}
        ]}})]
        db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(all=lambda: rows)))
        with (
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value=None)),
            patch.object(media_router, "check_tmdb_key", return_value=False),
            patch.object(media_router.tmdb, "get_movie_light", AsyncMock()) as lookup,
        ):
            result = await media_router.search_upcoming_movies(ids=[1], db=db, current_user=SimpleNamespace(id=7))
        lookup.assert_not_awaited()
        self.assertEqual(result[1]["parts"][0]["tmdb_id"], 2)
        self.assertEqual(result[1]["parts"][0]["release_date"], "2999-01-01")

    async def test_unavailable_tmdb_uses_local_metadata(self):
        rows = [(1, "Local", "2999-01-01", "Planned", {})]
        db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(all=lambda: rows)))
        with (
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router.tmdb, "get_movie_light", AsyncMock(side_effect=media_router.tmdb.TMDBUnavailable("unavailable"))),
            self.assertLogs(media_router.logger, level="ERROR"),
        ):
            result = await media_router.search_upcoming_movies(ids=[1], db=db, current_user=SimpleNamespace(id=7))
        self.assertEqual(result[1]["current"]["release_date"], "2999-01-01")


class SearchUpcomingMoviesHttpTests(unittest.TestCase):
    def test_batch_response_and_validation(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        app = FastAPI()
        app.include_router(media_router.router, prefix="/media")
        rows = SimpleNamespace(all=lambda: [])
        app.dependency_overrides[media_router.get_db] = lambda: SimpleNamespace(execute=AsyncMock(return_value=rows))
        app.dependency_overrides[media_router.get_optional_user_or_api_key] = lambda: SimpleNamespace(id=7)
        with (
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router.tmdb, "get_movie_light", AsyncMock(return_value={
                "id": 42, "title": "Upcoming", "status": "Planned"
            })),
            TestClient(app) as client,
        ):
            response = client.get("/media/search-upcoming-movies?ids=42")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["42"]["current"]["status"], "Planned")
            self.assertEqual(client.get("/media/search-upcoming-movies?ids=0").status_code, 422)
            self.assertEqual(client.get("/media/search-upcoming-movies", params=[("ids", str(i)) for i in range(1, 62)]).status_code, 422)


def _pos(sid, canon_season, canon_episode, display_season, display_episode, order_key="tvdb:dvd"):
    return ShowEpisodePosition(
        series_tmdb_id=sid, order_key=order_key,
        display_season=display_season, display_episode=display_episode,
        tmdb_episode_id=1,
        tmdb_season_number=canon_season, tmdb_episode_number=canon_episode,
    )


class AttachEpisodeOrderFieldsTests(unittest.TestCase):
    """#174: every surface renders a show's episodes in the ordering the user
    picked for it - _attach_episode_order_fields attaches the order key plus
    display_season_number/display_episode_number from ShowEpisodePosition."""

    def test_episode_gets_display_position(self) -> None:
        item = {"type": "episode", "show_tmdb_id": 100, "season_number": 4, "episode_number": 12}
        _attach_episode_order_fields(
            item, {100: "tvdb:dvd"}, {(100, 4, 12): _pos(100, 4, 12, 3, 8)},
        )
        self.assertEqual(item["show_episode_order"], "tvdb:dvd")
        self.assertEqual(item["display_season_number"], 3)
        self.assertEqual(item["display_episode_number"], 8)

    def test_tvdb_sourced_episode_never_gets_a_translated_position(self) -> None:
        item = {
            "type": "episode", "show_tmdb_id": 100,
            "season_number": 4, "episode_number": 12, "tvdb_sourced": True,
        }
        _attach_episode_order_fields(
            item, {100: "tvdb:dvd"}, {(100, 4, 12): _pos(100, 4, 12, 9, 99)},
        )
        self.assertEqual(item["show_episode_order"], "tvdb:dvd")
        self.assertNotIn("display_season_number", item)
        self.assertNotIn("display_episode_number", item)

    def test_episode_with_no_positions_only_sets_key(self) -> None:
        item = {"type": "episode", "show_tmdb_id": 100, "season_number": 4, "episode_number": 12}
        _attach_episode_order_fields(item, {100: "tmdb:group:abc"}, {})
        self.assertEqual(item["show_episode_order"], "tmdb:group:abc")
        self.assertNotIn("display_season_number", item)

    def test_aired_key_is_a_noop(self) -> None:
        item = {"type": "episode", "show_tmdb_id": 100, "season_number": 4, "episode_number": 12}
        _attach_episode_order_fields(
            item, {100: "tmdb:aired"}, {(100, 4, 12): _pos(100, 4, 12, 3, 8)},
        )
        self.assertNotIn("show_episode_order", item)
        self.assertNotIn("display_season_number", item)

    def test_episode_with_no_key_is_a_noop(self) -> None:
        item = {"type": "episode", "show_tmdb_id": 100, "season_number": 4, "episode_number": 12}
        _attach_episode_order_fields(item, {}, {})
        self.assertNotIn("show_episode_order", item)

    def test_season_list_item_picks_lowest_episode_numbers_display_season(self) -> None:
        item = {"type": "series", "tmdb_id": 100, "season_number": 4}
        _attach_episode_order_fields(item, {100: "tvdb:dvd"}, {
            (100, 4, 5): _pos(100, 4, 5, 3, 1),
            (100, 4, 1): _pos(100, 4, 1, 3, 9),
            (100, 5, 1): _pos(100, 5, 1, 4, 1),
        })
        self.assertEqual(item["show_episode_order"], "tvdb:dvd")
        # Lowest canonical episode in season 4 is episode 1 -> display season 3.
        self.assertEqual(item["display_season_number"], 3)
        self.assertNotIn("display_episode_number", item)

    def test_whole_show_item_sets_key_without_season_fields(self) -> None:
        item = {"type": "series", "tmdb_id": 100}
        _attach_episode_order_fields(item, {100: "tvdb:dvd"}, {(100, 4, 12): _pos(100, 4, 12, 3, 8)})
        self.assertEqual(item["show_episode_order"], "tvdb:dvd")
        self.assertNotIn("display_season_number", item)

    def test_movie_item_is_a_noop(self) -> None:
        item = {"type": "movie", "tmdb_id": 550}
        _attach_episode_order_fields(item, {550: "tvdb:dvd"}, {})
        self.assertNotIn("show_episode_order", item)
class ResolveAddOverridesTests(unittest.TestCase):
    """The customize-on-add popup lets an admin override the root folder/
    quality profile/tags/season-folder for a single Radarr/Sonarr add - this
    must only ever apply for an admin, regardless of the *_customize_on_add
    settings (those only control whether the frontend shows the picker)."""

    def test_admin_overrides_are_honored(self) -> None:
        overrides = RequestOverrides(root_folder="/movies-4k")
        self.assertIs(_resolve_add_overrides(overrides, True), overrides)

    def test_non_admin_overrides_are_ignored(self) -> None:
        overrides = RequestOverrides(root_folder="/movies-4k")
        self.assertIsNone(_resolve_add_overrides(overrides, False))

    def test_no_overrides_sent_is_a_noop_for_an_admin(self) -> None:
        self.assertIsNone(_resolve_add_overrides(None, True))

    def test_no_overrides_sent_is_a_noop_for_a_non_admin(self) -> None:
        self.assertIsNone(_resolve_add_overrides(None, False))


class _FakeExecResult:
    def all(self):
        return []

    def scalars(self):
        return self

    def first(self):
        return None


class TmdbListStudioParamsTests(unittest.IsolatedAsyncioTestCase):
    """/media/tmdb/list with network=/company= drives the /network/{id} and
    /studio/{id} browse pages: network is TV-only and the vote-count floor is
    dropped so a whole back-catalogue shows."""

    async def _call(self, **kwargs):
        base = dict(
            type=MediaType.movie, category="popular", page=1, genre=[], year=[],
            min_rating=None, status=None, original_language=None, network=None,
            company=None, collection=[], watch=[], arr=[], in_list=[], exclude_language=[], exclude_genre=[], my_rating=[],
            db=SimpleNamespace(execute=AsyncMock(return_value=_FakeExecResult())),
            current_user=SimpleNamespace(id=7),
        )
        base.update(kwargs)
        discover_shows = AsyncMock(return_value={"results": [], "page": 1, "total_pages": 1, "total_results": 0})
        discover_movies = AsyncMock(return_value={"results": [], "page": 1, "total_pages": 1, "total_results": 0})
        with patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="k")), \
             patch.object(media_router, "check_tmdb_key", lambda _k: True), \
             patch.object(media_router, "get_user_metadata_language", AsyncMock(return_value=None)), \
             patch.object(media_router, "enrich_with_state", AsyncMock(side_effect=lambda db, uid, items: items)), \
             patch.object(media_router.tmdb, "discover_shows", discover_shows), \
             patch.object(media_router.tmdb, "discover_movies", discover_movies):
            await media_router.get_tmdb_list(**base)
        return discover_shows, discover_movies

    async def test_network_forces_series_and_zero_vote_floor(self) -> None:
        shows, movies = await self._call(type=MediaType.movie, network=9)
        movies.assert_not_called()
        shows.assert_awaited_once()
        kw = shows.await_args.kwargs
        self.assertEqual(kw["with_networks"], 9)
        self.assertEqual(kw["vote_count_min"], 0)

    async def test_company_passes_with_companies_to_movies(self) -> None:
        shows, movies = await self._call(type=MediaType.movie, company=1957)
        movies.assert_awaited_once()
        kw = movies.await_args.kwargs
        self.assertEqual(kw["with_companies"], 1957)
        self.assertEqual(kw["vote_count_min"], 0)

    async def test_plain_list_keeps_default_vote_floor(self) -> None:
        shows, movies = await self._call(type=MediaType.series, genre=["Drama"])
        shows.assert_awaited_once()
        self.assertIsNone(shows.await_args.kwargs["vote_count_min"])
        self.assertIsNone(shows.await_args.kwargs["with_networks"])


class TmdbListExcludeLanguageTests(unittest.IsolatedAsyncioTestCase):
    """exclude_language drops titles by original language from the plain
    trending/popular list too (TMDB has no without_original_language), and
    excluding Chinese also drops TMDB's separate Cantonese code."""

    RESULTS = [
        {"id": 1, "name": "English", "original_language": "en"},
        {"id": 2, "name": "Mandarin", "original_language": "zh"},
        {"id": 3, "name": "Cantonese", "original_language": "cn"},
        {"id": 4, "name": "Japanese", "original_language": "ja"},
        {"id": 5, "name": "Unknown"},
    ]

    async def _titles(self, exclude, category="trending"):
        trending = AsyncMock(return_value={"results": self.RESULTS, "page": 1, "total_pages": 1, "total_results": 5})
        with patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="k")), \
             patch.object(media_router, "check_tmdb_key", lambda _k: True), \
             patch.object(media_router, "get_user_metadata_language", AsyncMock(return_value=None)), \
             patch.object(media_router, "enrich_with_state", AsyncMock(side_effect=lambda db, uid, items: items)), \
             patch.object(media_router.tmdb, "get_trending_shows", trending):
            out = await media_router.get_tmdb_list(
                type=MediaType.series, category=category, page=1, genre=[], year=[], min_rating=None,
                status=None, original_language=None, network=None, company=None, collection=[],
                watch=[], arr=[], in_list=[], exclude_language=exclude, exclude_genre=[], my_rating=[],
                db=SimpleNamespace(execute=AsyncMock(return_value=_FakeExecResult())),
                current_user=SimpleNamespace(id=7),
            )
        return [r["title"] for r in out["results"]]

    async def test_no_exclusion_keeps_everything(self) -> None:
        self.assertEqual(len(await self._titles([])), 5)

    async def test_excluding_chinese_also_drops_cantonese(self) -> None:
        self.assertEqual(await self._titles(["zh"]), ["English", "Japanese", "Unknown"])

    async def test_several_languages_can_be_excluded(self) -> None:
        self.assertEqual(await self._titles(["zh", "ja"]), ["English", "Unknown"])

    async def test_codes_are_case_insensitive(self) -> None:
        self.assertEqual(await self._titles(["EN"]), ["Mandarin", "Cantonese", "Japanese", "Unknown"])


class TmdbListExcludeGenreTests(unittest.IsolatedAsyncioTestCase):
    """exclude_genre goes to TMDB discover as without_genres, and forces the
    discover path even for the plain trending category."""

    async def _call(self, media_type, exclude):
        disc = AsyncMock(return_value={"results": [], "page": 1, "total_pages": 1, "total_results": 0})
        name = "discover_movies" if media_type == MediaType.movie else "discover_shows"
        with patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="k")), \
             patch.object(media_router, "check_tmdb_key", lambda _k: True), \
             patch.object(media_router, "get_user_metadata_language", AsyncMock(return_value=None)), \
             patch.object(media_router.tmdb, name, disc), \
             patch.object(media_router.tmdb, "get_trending_movies", AsyncMock(return_value={"results": []})):
            await media_router.get_tmdb_list(
                type=media_type, category="trending", page=1, genre=[], year=[], min_rating=None,
                status=None, original_language=None, network=None, company=None, collection=[],
                watch=[], arr=[], in_list=[], exclude_language=[], exclude_genre=exclude,
                db=SimpleNamespace(execute=AsyncMock(return_value=_FakeExecResult())),
                current_user=SimpleNamespace(id=7),
            )
        return disc

    async def test_movie_exclusion_maps_names_to_ids(self) -> None:
        disc = await self._call(MediaType.movie, ["Horror", "Nope"])
        disc.assert_awaited()
        self.assertEqual(disc.await_args.kwargs["without_genre_ids"], [media_router.MOVIE_GENRE_IDS["Horror"]])

    async def test_show_exclusion_maps_names_to_ids(self) -> None:
        disc = await self._call(MediaType.series, ["Reality"])
        self.assertEqual(disc.await_args.kwargs["without_genre_ids"], [media_router.TV_GENRE_IDS["Reality"]])

    async def test_no_exclusion_passes_none(self) -> None:
        disc = await self._call(MediaType.movie, [])
        self.assertTrue(disc.await_count == 0)


if __name__ == "__main__":
    unittest.main()


class _Rows:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows


class SearchMetadataLanguageTests(unittest.IsolatedAsyncioTestCase):
    """#417: search results showed TMDB's English title under a French poster."""

    def _fake_db(self, local_rows=()):
        db = SimpleNamespace()
        db.execute = AsyncMock(side_effect=lambda *_a, **_k: _Rows(list(local_rows)))
        return db

    async def _search(self, lang, db=None, local_title=None):
        tmdb_show = {
            "id": 42, "name": "Surveillant !" if lang == "fr" else "Discipline and Punish",
            "overview": "fr overview" if lang == "fr" else "en overview",
            "poster_path": "/p.jpg", "first_air_date": "2026-01-01",
        }
        search_shows = AsyncMock(return_value={"results": [tmdb_show], "total_pages": 1, "total_results": 1})
        with (
            patch.object(media_router, "get_user_metadata_language", AsyncMock(return_value=lang)),
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router, "enrich_with_state", AsyncMock()),
            patch.object(media_router.tmdb, "search_shows", search_shows),
        ):
            result = await media_router.search_media(
                q="Surveillant", type="series", year=None, page=1, in_library=False,
                db=db or self._fake_db(), current_user=SimpleNamespace(id=1),
            )
        return result, search_shows

    async def test_language_is_passed_to_tmdb(self):
        result, search_shows = await self._search("fr")
        self.assertEqual(search_shows.await_args.kwargs["language"], "fr")
        self.assertEqual(result["results"][0]["title"], "Surveillant !")

    async def test_no_language_leaves_the_default_call_alone(self):
        _, search_shows = await self._search(None)
        self.assertIsNone(search_shows.await_args.kwargs["language"])

    async def test_library_item_takes_the_localized_title(self):
        item = {"id": 7, "title": "Discipline and Punish", "overview": "en overview", "poster_path": None}
        db = self._fake_db()
        with patch.object(media_router, "format_media", return_value=item):
            # First query is the local-library lookup; later ones find nothing.
            db.execute = AsyncMock(side_effect=[
                SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [
                    SimpleNamespace(tmdb_id=42, media_type=MediaType.series, id=7),
                ])),
                _Rows([]),
                _Rows([]),
            ])
            with patch.object(media_router, "get_media_translations", AsyncMock(return_value={})):
                result, _ = await self._search("fr", db=db)
        self.assertEqual(result["results"][0]["title"], "Surveillant !")
        self.assertTrue(result["results"][0]["in_library"])

    async def test_stored_translation_wins_for_library_items(self):
        item = {"id": 7, "title": "Discipline and Punish", "overview": "x", "poster_path": None}
        db = self._fake_db()
        with patch.object(media_router, "format_media", return_value=item):
            db.execute = AsyncMock(side_effect=[
                SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [
                    SimpleNamespace(tmdb_id=42, media_type=MediaType.series, id=7),
                ])),
                _Rows([]),
                _Rows([]),
            ])
            stored = {7: {"title": "Surveillant (stocke)", "overview": None, "tagline": None, "poster_path": None}}
            with patch.object(media_router, "get_media_translations", AsyncMock(return_value=stored)):
                result, _ = await self._search("fr", db=db)
        self.assertEqual(result["results"][0]["title"], "Surveillant (stocke)")


class SearchExactTitleRankingTests(unittest.IsolatedAsyncioTestCase):
    async def test_exact_show_title_ranks_above_more_popular_partial_match(self):
        db = SimpleNamespace(execute=AsyncMock(return_value=_Rows([])))
        shows = AsyncMock(return_value={
            "results": [
                {"id": 1, "name": "Twin Peaks", "popularity": 100},
                {"id": 2, "name": "The Twin", "popularity": 1},
            ],
            "total_pages": 1,
            "total_results": 2,
        })
        with (
            patch.object(media_router, "get_user_metadata_language", AsyncMock(return_value=None)),
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router, "enrich_with_state", AsyncMock()),
            patch.object(media_router.tmdb, "search_shows", shows),
        ):
            result = await media_router.search_media(
                q="THE TWIN", type="series", year=None, page=1, in_library=False,
                db=db, current_user=SimpleNamespace(id=1),
            )

        self.assertEqual([item["title"] for item in result["results"]], ["The Twin", "Twin Peaks"])

    async def test_adjacent_letter_typo_finds_exact_show_title(self):
        db = SimpleNamespace(execute=AsyncMock(return_value=_Rows([])))

        async def search_shows(query, **_kwargs):
            if query == "one piece":
                return {
                    "results": [{"id": 42, "name": "One Piece", "popularity": 10}],
                    "total_pages": 1,
                    "total_results": 1,
                }
            return {"results": [], "total_pages": 1, "total_results": 0}

        with (
            patch.object(media_router, "get_user_metadata_language", AsyncMock(return_value=None)),
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router, "enrich_with_state", AsyncMock()),
            patch.object(media_router.tmdb, "search_shows", AsyncMock(side_effect=search_shows)),
        ):
            result = await media_router.search_media(
                q="one peice", type="series", year=None, page=1, in_library=False,
                db=db, current_user=SimpleNamespace(id=1),
            )

        self.assertEqual([item["title"] for item in result["results"]], ["One Piece"])


class PersonalizedRecommendationsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.preferences = AsyncMock(return_value={})
        patcher = patch.object(media_router, "_recommendation_preferences", self.preferences)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _db(self, rated, movies=(), shows=(), sources=()):
        return SimpleNamespace(execute=AsyncMock(side_effect=[
            SimpleNamespace(scalar_one_or_none=lambda: None),
            _Rows([]),
            _Rows([]),
            _Rows(rated),
            _Rows([(item,) for item in movies]),
            _Rows([(item,) for item in shows]),
            _Rows(sources),
        ]))

    async def test_source_exclusions_and_rotations_apply_to_both_types(self):
        self.preferences.return_value = {
            "movie": SimpleNamespace(excluded_ids=[1], rotation=1),
            "series": SimpleNamespace(excluded_ids=[21], rotation=1),
        }
        rated = [(item, MediaType.movie) for item in range(1, 14)]
        rated += [(item, MediaType.series) for item in range(21, 25)]
        movies = AsyncMock(return_value={"results": []})
        shows = AsyncMock(return_value={"results": []})
        with (
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router, "_dropped_tmdb_ids", AsyncMock(return_value=(set(), set()))),
            patch.object(media_router, "enrich_with_state", AsyncMock()),
            patch.object(media_router.tmdb, "get_movie_recommendations", movies),
            patch.object(media_router.tmdb, "get_show_recommendations", shows),
        ):
            await media_router.recommended(self._db(rated, movies=[1], shows=[21]), SimpleNamespace(id=7))

        self.assertEqual([call.args[0] for call in movies.await_args_list], list(range(3, 13)))
        self.assertEqual([call.args[0] for call in shows.await_args_list], [23, 24, 22])

    async def test_show_seeds_expand_to_ten_unique_rated_and_recent_titles(self):
        rated = [(item, MediaType.series) for item in range(1, 9)]
        watched = [4, 7, 9, 10, 11, 12, 13]
        show_recommendations = AsyncMock(side_effect=lambda tmdb_id, api_key: {
            "results": [{"id": 1000 + tmdb_id, "name": f"Show {tmdb_id}"}]
        })
        db = self._db(rated, shows=watched)
        with (
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router, "_dropped_tmdb_ids", AsyncMock(return_value=(set(), {2}))),
            patch.object(media_router, "enrich_with_state", AsyncMock()),
            patch.object(media_router.tmdb, "get_show_recommendations", show_recommendations),
        ):
            result = await media_router.recommended(db, SimpleNamespace(id=7))

        selected = [call.args[0] for call in show_recommendations.await_args_list]
        self.assertEqual(selected, [1, 3, 4, 5, 6, 7, 9, 10, 8, 11])
        self.assertEqual([item["tmdb_id"] for item in result["results"]], [1000 + item for item in selected])
        from sqlalchemy.dialects import postgresql
        rating_sql = str(db.execute.await_args_list[3].args[0].compile(dialect=postgresql.dialect()))
        self.assertIn("PARTITION BY media.media_type", rating_sql)

    async def test_show_seeds_fill_from_recent_watches_without_ratings(self):
        show_recommendations = AsyncMock(return_value={"results": []})
        with (
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router, "_dropped_tmdb_ids", AsyncMock(return_value=(set(), set()))),
            patch.object(media_router, "enrich_with_state", AsyncMock()),
            patch.object(media_router.tmdb, "get_show_recommendations", show_recommendations),
        ):
            await media_router.recommended(self._db([], shows=range(1, 13)), SimpleNamespace(id=7))
        self.assertEqual([call.args[0] for call in show_recommendations.await_args_list], list(range(1, 11)))

    async def test_source_actions_exclude_restore_and_refresh(self):
        settings = SimpleNamespace(excluded_ids=[], rotation=0)
        db = SimpleNamespace(
            execute=AsyncMock(side_effect=lambda *_: SimpleNamespace(scalar_one=lambda: settings)),
            commit=AsyncMock(),
        )
        user = SimpleNamespace(id=7)
        for action in ("exclude", "exclude", "restore"):
            await media_router.update_recommendation_source_settings(
                "series", media_router.RecommendationSourceAction(action=action, tmdb_id=21), db, user
            )
            self.assertEqual(settings.excluded_ids, [] if action == "restore" else [21])
        await media_router.update_recommendation_source_settings(
            "series", media_router.RecommendationSourceAction(action="refresh"), db, user
        )
        self.assertEqual(settings.rotation, 1)
        self.assertEqual(db.commit.await_count, 4)
        with self.assertRaises(HTTPException):
            await media_router.update_recommendation_source_settings(
                "series", media_router.RecommendationSourceAction(action="exclude"), db, user
            )

    async def test_excluded_sources_remain_restorable_when_metadata_is_missing(self):
        settings = SimpleNamespace(excluded_ids=[42, 43])
        db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(
            scalar_one_or_none=lambda: settings
        )))
        with patch.object(media_router, "_recommendation_sources", AsyncMock(return_value=[
            {"tmdb_id": 42, "title": "Known show", "release_date": None}
        ])):
            result = await media_router.recommendation_source_settings("series", db, SimpleNamespace(id=7))
        self.assertEqual(result["excluded"], [
            {"tmdb_id": 42, "title": "Known show", "release_date": None},
            {"tmdb_id": 43, "title": "TMDB #43", "release_date": None},
        ])

    def test_rotation_handles_small_and_empty_candidate_pools(self):
        select_seeds = media_router._rotated_recommendation_seeds
        self.assertEqual(select_seeds([], [], 1, 1, 2, 1), [])
        self.assertEqual(select_seeds([1], [], 1, 1, 2, 4), [1])
        self.assertEqual(select_seeds([1, 2, 3], [], 1, 1, 2, 1), [2, 3])
        self.assertEqual(select_seeds([1, 2, 3], [], 1, 1, 2, 3), [1, 2])

    async def test_show_sources_include_rated_and_watched_shows_in_seed_order(self):
        from sqlalchemy.dialects import postgresql

        rated = [(21, MediaType.series), (23, MediaType.series)]
        db = self._db(rated, shows=[22], sources=[
            (22, "Watched show", "2021-01-01", 0),
            (22, "Duplicate media row", None, 1),
            (21, "Rated show", "2022-01-01", 1),
        ])
        show_recommendations = AsyncMock(side_effect=lambda tmdb_id, api_key: {
            "results": [{"id": 1000 + tmdb_id, "name": f"Show {tmdb_id}"}]
        })
        with (
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router, "_dropped_tmdb_ids", AsyncMock(return_value=(set(), {23}))),
            patch.object(media_router, "enrich_with_state", AsyncMock()),
            patch.object(media_router.tmdb, "get_show_recommendations", show_recommendations),
        ):
            result = await media_router.recommended(db, SimpleNamespace(id=7), include_show_sources=True)

        self.assertEqual(result["show_sources"], [
            {"tmdb_id": 21, "title": "Rated show", "release_date": "2022-01-01"},
            {"tmdb_id": 22, "title": "Watched show", "release_date": "2021-01-01"},
        ])
        self.assertEqual([item["tmdb_id"] for item in result["results"]], [1021, 1022])
        sql = str(db.execute.await_args.args[0].compile(dialect=postgresql.dialect()))
        self.assertIn("FROM shows", sql)
        self.assertIn("UNION ALL", sql)
        self.assertIn("FROM media", sql)

    async def test_failed_show_source_is_not_reported(self):
        db = self._db([(21, MediaType.series)], shows=[22], sources=[
            (21, "Rated show", None, 0),
        ])

        async def recommendations(tmdb_id, api_key):
            if tmdb_id == 22:
                raise RuntimeError("TMDB unavailable")
            return {"results": []}

        with (
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router, "_dropped_tmdb_ids", AsyncMock(return_value=(set(), set()))),
            patch.object(media_router, "enrich_with_state", AsyncMock()),
            patch.object(media_router.logger, "exception"),
            patch.object(media_router.tmdb, "get_show_recommendations", AsyncMock(side_effect=recommendations)),
        ):
            result = await media_router.recommended(db, SimpleNamespace(id=7), include_show_sources=True)

        self.assertEqual(result["show_sources"], [{"tmdb_id": 21, "title": "Rated show", "release_date": None}])

    async def test_movie_sources_match_successful_seeds_in_selection_order(self):
        rated = [(11, MediaType.movie), (12, MediaType.movie), (14, MediaType.movie)]
        db = self._db(rated, movies=[13], sources=[
            (13, "Recent movie", None),
            (12, "Failed movie", "2020-01-01"),
            (11, "Rated movie", "2022-01-01"),
        ])

        async def recommendations(tmdb_id, api_key):
            if tmdb_id == 12:
                raise RuntimeError("TMDB unavailable")
            return {"results": [{"id": 1000 + tmdb_id, "title": f"Pick {tmdb_id}"}]}

        with (
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router, "_dropped_tmdb_ids", AsyncMock(return_value=({14}, set()))),
            patch.object(media_router, "enrich_with_state", AsyncMock()),
            patch.object(media_router.logger, "exception"),
            patch.object(media_router.tmdb, "get_movie_recommendations", AsyncMock(side_effect=recommendations)),
        ):
            result = await media_router.recommended(db, SimpleNamespace(id=7), include_movie_sources=True)

        self.assertEqual(result["movie_sources"], [
            {"tmdb_id": 11, "title": "Rated movie", "release_date": "2022-01-01"},
            {"tmdb_id": 13, "title": "Recent movie", "release_date": None},
        ])
        self.assertEqual([item["tmdb_id"] for item in result["results"]], [1011, 1013])

    async def test_movie_sources_are_not_looked_up_unless_requested(self):
        db = self._db([(11, MediaType.movie)])
        with (
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router, "_dropped_tmdb_ids", AsyncMock(return_value=(set(), set()))),
            patch.object(media_router, "enrich_with_state", AsyncMock()),
            patch.object(media_router.tmdb, "get_movie_recommendations", AsyncMock(return_value={"results": []})),
        ):
            result = await media_router.recommended(db, SimpleNamespace(id=7))

        self.assertEqual(result["movie_sources"], [])
        self.assertEqual(db.execute.await_count, 6)

    async def test_movie_seeds_expand_to_ten_unique_rated_and_recent_titles(self):
        rated = [(item, MediaType.movie) for item in range(1, 9)]
        watched = [4, 7, 9, 10, 11, 12, 13]
        movie_recommendations = AsyncMock(
            side_effect=lambda tmdb_id, api_key: {
                "results": [{"id": 1000 + tmdb_id, "title": f"Movie {tmdb_id}"}]
            }
        )
        with (
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router, "_dropped_tmdb_ids", AsyncMock(return_value=({2}, set()))),
            patch.object(media_router, "enrich_with_state", AsyncMock()),
            patch.object(media_router.tmdb, "get_movie_recommendations", movie_recommendations),
        ):
            result = await media_router.recommended(self._db(rated, movies=watched), SimpleNamespace(id=7))

        selected = [call.args[0] for call in movie_recommendations.await_args_list]
        self.assertEqual(selected, [1, 3, 4, 5, 6, 7, 9, 10, 8, 11])
        self.assertEqual([item["tmdb_id"] for item in result["results"]], [1000 + item for item in selected])

    async def test_movie_seeds_fill_from_recent_watches_without_ratings(self):
        movie_recommendations = AsyncMock(return_value={"results": []})
        with (
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router, "_dropped_tmdb_ids", AsyncMock(return_value=(set(), set()))),
            patch.object(media_router, "enrich_with_state", AsyncMock()),
            patch.object(media_router.tmdb, "get_movie_recommendations", movie_recommendations),
        ):
            await media_router.recommended(self._db([], movies=range(1, 13)), SimpleNamespace(id=7))

        self.assertEqual([call.args[0] for call in movie_recommendations.await_args_list], list(range(1, 11)))

    async def test_ratings_and_recent_watches_seed_recommendations_and_known_titles_are_excluded(self):
        profile = SimpleNamespace(disliked_genres=[], movie_genres=[], show_genres=[])
        db = SimpleNamespace(execute=AsyncMock(side_effect=[
            SimpleNamespace(scalar_one_or_none=lambda: profile),
            _Rows([(502,)]),
            _Rows([(502,)]),
            _Rows([(11, MediaType.movie), (21, MediaType.series)]),
            _Rows([(12,)]),
            _Rows([(22,)]),
        ]))
        candidates = [
            {"id": 501, "title": "Dropped", "name": "Dropped", "genre_ids":[]},
            {"id": 502, "title": "Collected", "name": "Collected", "genre_ids":[]},
            {"id": 503, "title": "Watched", "name": "Watched", "genre_ids":[]},
            {"id": 504, "title": "Movie pick", "name": "Show pick", "genre_ids":[]},
        ]
        movie_recommendations = AsyncMock(return_value={"results": candidates})
        show_recommendations = AsyncMock(return_value={"results": candidates})

        async def mark_watched(_db, _user_id, items):
            for item in items:
                if item["tmdb_id"] == 503:
                    item["watched"] = True

        with (
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router, "_dropped_tmdb_ids", AsyncMock(return_value=({501}, {501}))),
            patch.object(media_router, "enrich_with_state", AsyncMock(side_effect=mark_watched)),
            patch.object(media_router.tmdb, "get_movie_recommendations", movie_recommendations),
            patch.object(media_router.tmdb, "get_show_recommendations", show_recommendations),
        ):
            result = await media_router.recommended(db, SimpleNamespace(id=7))

        self.assertEqual(
            {call.args[0] for call in movie_recommendations.await_args_list},
            {11, 12},
        )
        self.assertEqual(
            {call.args[0] for call in show_recommendations.await_args_list},
            {21, 22},
        )
        self.assertEqual(
            {(item["type"], item["tmdb_id"]) for item in result["results"]},
            {(MediaType.movie, 504), (MediaType.series, 504)},
        )

    async def test_complete_recommendations_have_stable_order_and_are_not_cut_off(self):
        movie_candidates = [{"id": n, "title": f"Movie {n}"} for n in range(100, 125)]
        show_candidates = [{"id": n, "name": f"Show {n}"} for n in range(200, 225)]
        with (
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router, "_dropped_tmdb_ids", AsyncMock(return_value=(set(), set()))),
            patch.object(media_router, "enrich_with_state", AsyncMock()),
            patch.object(media_router.tmdb, "get_movie_recommendations", AsyncMock(return_value={"results": movie_candidates})),
            patch.object(media_router.tmdb, "get_show_recommendations", AsyncMock(return_value={"results": show_candidates})),
        ):
            rated = [(11, MediaType.movie), (21, MediaType.series)]
            first = await media_router.recommended(self._db(rated), SimpleNamespace(id=7))
            second = await media_router.recommended(self._db(rated), SimpleNamespace(id=7))

        self.assertEqual(first, second)
        movies = [item["tmdb_id"] for item in first["results"] if item["type"] == MediaType.movie]
        shows = [item["tmdb_id"] for item in first["results"] if item["type"] == MediaType.series]
        self.assertEqual(movies, list(range(100, 125)))
        self.assertEqual(shows, list(range(200, 225)))

    async def test_friend_recommendations_include_high_ratings_and_exclude_known_titles(self):
        from datetime import datetime

        media = SimpleNamespace(
            id=51,
            tmdb_id=501,
            title="Friend Favorite",
            poster_path="/poster.jpg",
            backdrop_path="/backdrop.jpg",
            release_date="2024-01-01",
            tmdb_rating=8.2,
            adult=False,
        )
        rating = SimpleNamespace(rating=9.0, rated_at=datetime(2024, 1, 2))
        db = SimpleNamespace(execute=AsyncMock(side_effect=[
            SimpleNamespace(all=lambda: [(rating, media, None)]),
            SimpleNamespace(all=lambda: [(502,)]),
        ]))

        with (
            patch.object(media_router, "friend_ids", AsyncMock(return_value=[8, 9])),
            patch.object(media_router, "_dropped_tmdb_ids", AsyncMock(return_value=({502}, set()))),
            patch.object(media_router, "enrich_with_state", AsyncMock()),
            patch.object(media_router.tmdb, "poster_url", side_effect=lambda path, size="w500": path),
        ):
            result = await media_router.friend_recommendations(
                db,
                SimpleNamespace(id=7),
            )

        self.assertEqual(len(result["results"]), 1)
        self.assertEqual(result["results"][0]["tmdb_id"], 501)
        self.assertEqual(result["results"][0]["friend_rating"], 9.0)
        self.assertEqual(result["results"][0]["friend_rating_count"], 1)

    async def test_all_tmdb_requests_failing_is_reported(self):
        with (
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router, "_dropped_tmdb_ids", AsyncMock(return_value=(set(), set()))),
            patch.object(media_router.tmdb, "get_movie_recommendations", AsyncMock(side_effect=RuntimeError("TMDB unavailable"))),
            self.assertLogs(media_router.logger, level="ERROR"),
            self.assertRaises(HTTPException) as raised,
        ):
            await media_router.recommended(self._db([(11, MediaType.movie)]), SimpleNamespace(id=7))
        self.assertEqual(raised.exception.status_code, 502)


class WatchedGenreRecommendationsTests(unittest.IsolatedAsyncioTestCase):
    def test_genres_are_ranked_by_completed_play_counts_and_deduplicated(self):
        rows = [
            (["Drama", "Drama", {"name": "Action"}], 3),
            ([{"name": "Action"}, "Comedy", "Unknown"], 4),
            (None, 5),
        ]
        self.assertEqual(
            media_router._top_watched_genres(rows, media_router.MOVIE_GENRE_IDS, {"Comedy"}),
            [("Action", 28), ("Drama", 18)],
        )

    async def test_sections_use_separate_watch_history_and_filter_candidates(self):
        profile = SimpleNamespace(disliked_genres=["Horror"], movie_genres=[], show_genres=[])
        db = SimpleNamespace(execute=AsyncMock(side_effect=[
            SimpleNamespace(scalar_one_or_none=lambda: profile),
            _Rows([(["Drama"], 3), (["Horror"], 20)]),
            _Rows([(["Comedy"], 5)]),
        ]))
        movies = AsyncMock(return_value={"results": [
            {"id": 1, "title": "Collected"}, {"id": 2, "title": "Dropped"},
            {"id": 3, "title": "Watched"}, {"id": 4, "title": "Movie"},
        ]})
        shows = AsyncMock(return_value={"results": [
            {"id": 5, "name": "Started"}, {"id": 6, "name": "Show"},
        ]})

        async def state(_db, _user_id, items):
            for item in items:
                item["watched"] = item["tmdb_id"] == 3
                item["watch_started"] = item["tmdb_id"] == 5

        with (
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router, "get_user_metadata_language", AsyncMock(return_value="fr")),
            patch.object(media_router, "_dropped_tmdb_ids", AsyncMock(return_value=({2}, set()))),
            patch.object(media_router, "_movie_library_ids", AsyncMock(return_value={1})),
            patch.object(media_router, "_show_library_ids", AsyncMock(return_value=set())),
            patch.object(media_router, "enrich_with_state", AsyncMock(side_effect=state)),
            patch.object(media_router.tmdb, "discover_movies", movies),
            patch.object(media_router.tmdb, "discover_shows", shows),
        ):
            result = await media_router.watched_genre_recommendations(db, SimpleNamespace(id=7))

        movies.assert_awaited_once_with(genre_id=18, api_key="key", language="fr")
        shows.assert_awaited_once_with(genre_id=35, api_key="key", language="fr")
        self.assertEqual(
            [(s["type"], s["genre"], [item["tmdb_id"] for item in s["results"]]) for s in result["sections"]],
            [(MediaType.movie, "Drama", [4]), (MediaType.series, "Comedy", [6])],
        )

    async def test_no_watched_genres_skips_discovery(self):
        db = SimpleNamespace(execute=AsyncMock(side_effect=[
            SimpleNamespace(scalar_one_or_none=lambda: None), _Rows([]), _Rows([]),
        ]))
        with (
            patch.object(media_router, "get_user_tmdb_key", AsyncMock(return_value="key")),
            patch.object(media_router, "check_tmdb_key", return_value=True),
            patch.object(media_router.tmdb, "discover_movies", AsyncMock()) as discover,
        ):
            result = await media_router.watched_genre_recommendations(db, SimpleNamespace(id=7))
        self.assertEqual(result, {"sections": []})
        discover.assert_not_awaited()
