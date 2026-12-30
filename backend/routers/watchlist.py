from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.identity import find_media
from core.enrichment import is_unmapped_tvdb_episode
from db import get_db
from dependencies import get_current_user_or_api_key
from models.base import MediaType
from models.media import Media
from models.show import Show
from models.users import User
from models.watchlist import WatchlistItem
from routers.media import enrich_with_state

router = APIRouter()


async def _find_media(db: AsyncSession, media_type: MediaType, tmdb_id: int) -> Media | None:
    """The local Media row for a movie/series, if one exists. Ordered by id
    and limited so a rare duplicate row can't turn scalar_one_or_none into
    a 500 - same defensive pattern as history.py's next-up fallback."""
    return (await db.execute(
        select(Media)
        .where(Media.media_type == media_type, Media.tmdb_id == tmdb_id)
        .order_by(Media.id)
        .limit(1)
    )).scalars().first()


async def ensure_watchlist_item(db: AsyncSession, user_id: int, media_id: int) -> None:
    try:
        async with db.begin_nested():
            db.add(WatchlistItem(user_id=user_id, media_id=media_id))
            await db.flush()
    except IntegrityError:
        existing = (await db.execute(
            select(WatchlistItem.id).where(
                WatchlistItem.user_id == user_id, WatchlistItem.media_id == media_id,
                WatchlistItem.season_number.is_(None),
            )
        )).scalar_one_or_none()
        if existing is None:
            raise


@router.get("")
async def get_watchlist(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_or_api_key),
):
    """Everything the user saved to watch later - same {movies, shows} split
    as the dropped page so the frontend reuses the same grid and cards."""
    result = await db.execute(
        select(Media, WatchlistItem)
        .join(WatchlistItem, WatchlistItem.media_id == Media.id)
        .options(selectinload(Media.show))
        .where(WatchlistItem.user_id == current_user.id)
        .order_by(WatchlistItem.sort_order, WatchlistItem.added_at.desc(), WatchlistItem.id.desc())
    )
    rows = result.all()

    # A series' status/season layout lives on its Show row, not on the Media
    # stub - batch-fetched via the shared tmdb_id rather than per-item joins.
    series_tmdb_ids = {
        m.tmdb_id for m, _ in rows
        if m.media_type == MediaType.series and m.tmdb_id
    }
    shows_by_tmdb: dict[int, Show] = {}
    if series_tmdb_ids:
        show_result = await db.execute(select(Show).where(Show.tmdb_id.in_(series_tmdb_ids)))
        shows_by_tmdb = {s.tmdb_id: s for s in show_result.scalars().all()}

    movies: list[dict] = []
    shows: list[dict] = []
    items: list[dict] = []
    entries: list[dict] = []
    for media, watchlist_item in rows:
        item = {
            "id": media.id,
            "tmdb_id": media.tmdb_id, "tvdb_id": media.tvdb_id, "imdb_id": media.imdb_id,
            "type": media.media_type,
            "title": media.title,
            "overview": media.overview,
            "poster_path": media.poster_path,
            "backdrop_path": media.backdrop_path,
            "release_date": media.release_date,
            "tmdb_rating": media.tmdb_rating,
            "added_at": watchlist_item.added_at.isoformat() if watchlist_item.added_at else None,
            "season_number": watchlist_item.season_number if watchlist_item.season_number is not None else media.season_number,
            "episode_number": media.episode_number,
            "adult": media.adult,
            "tvdb_sourced": is_unmapped_tvdb_episode(media),
            "library": None,
        }
        show = media.show if media.media_type == MediaType.episode else shows_by_tmdb.get(media.tmdb_id)
        if show and (media.media_type == MediaType.episode or watchlist_item.season_number is not None):
            item.update(show_title=show.title, show_tmdb_id=show.tmdb_id, show_tvdb_id=show.tvdb_id,
                        show_poster_path=show.poster_path)
        elif media.media_type == MediaType.series and watchlist_item.season_number is not None:
            item.update(show_title=media.title, show_tmdb_id=media.tmdb_id, show_tvdb_id=media.tvdb_id,
                        show_poster_path=media.poster_path)
        entries.append({"id": watchlist_item.id, "media": item})
        if media.media_type == MediaType.movie:
            movies.append(item)
        elif media.media_type == MediaType.series and watchlist_item.season_number is None:
            show = shows_by_tmdb.get(media.tmdb_id) if media.tmdb_id else None
            item["status"] = show.status if show else None
            item["seasons"] = (show.tmdb_data or {}).get("seasons", []) if show else []
            shows.append(item)
        items.append(item)

    # Fills user_rating / in_library / watched (and "want" once media.py's
    # step lands) on the dicts in place - same call every listing makes.
    if items:
        await enrich_with_state(db, current_user.id, items)

    return {"movies": movies, "shows": shows, "items": entries}


class WatchlistItemAdd(BaseModel):
    media_type: MediaType
    media_id: int | None = None
    tmdb_id: int | None = None
    tvdb_id: int | None = None
    season_number: int | None = Field(default=None, ge=0)
    show_tmdb_id: int | None = Field(default=None, gt=0)
    episode_season: int | None = Field(default=None, ge=0)
    episode_number: int | None = Field(default=None, ge=0)


@router.post("/items", status_code=201)
async def add_watchlist_entry(
    body: WatchlistItemAdd,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_or_api_key),
):
    if body.media_type not in (MediaType.movie, MediaType.series, MediaType.episode):
        raise HTTPException(status_code=400, detail="Invalid media type")
    if body.season_number is not None and body.media_type != MediaType.series:
        raise HTTPException(status_code=400, detail="Season requires a show")
    media = await find_media(db, body.media_type, media_id=body.media_id, tmdb_id=body.tmdb_id, tvdb_id=body.tvdb_id)
    if media is None and body.media_type == MediaType.series and body.tvdb_id and not body.tmdb_id:
        from core.enrichment import get_or_create_tvdb_series_media
        media = await get_or_create_tvdb_series_media(db, body.tvdb_id)
    if media is None and body.media_type == MediaType.episode and body.show_tmdb_id \
            and body.episode_season is not None and body.episode_number is not None:
        from routers.media import get_user_tmdb_key
        from routers.trakt import _get_or_create_episode_media, _get_or_create_show
        api_key = await get_user_tmdb_key(db, current_user.id)
        show = await _get_or_create_show(db, body.show_tmdb_id, "", api_key)
        if show:
            media = await _get_or_create_episode_media(
                db, show.id, body.show_tmdb_id, body.episode_season, body.episode_number, api_key, {},
            )
            if media and body.tmdb_id and media.tmdb_id != body.tmdb_id:
                raise HTTPException(status_code=400, detail="Episode identity does not match the show")
    if media is None and body.tmdb_id and body.media_type in (MediaType.movie, MediaType.series):
        from core import tmdb
        from core.enrichment import create_media_safely
        from routers.media import get_user_tmdb_key
        api_key = await get_user_tmdb_key(db, current_user.id)
        data = await (tmdb.get_movie(body.tmdb_id, api_key=api_key) if body.media_type == MediaType.movie
                      else tmdb.get_show(body.tmdb_id, api_key=api_key))
        media, _ = await create_media_safely(
            db, body.tmdb_id, body.media_type,
            title=data.get("title" if body.media_type == MediaType.movie else "name") or "Unknown",
            poster_path=tmdb.poster_url(data.get("poster_path")),
            release_date=data.get("release_date" if body.media_type == MediaType.movie else "first_air_date"),
        )
    if media is None:
        raise HTTPException(status_code=404, detail="Media not found")
    existing = (await db.execute(select(WatchlistItem.id).where(
        WatchlistItem.user_id == current_user.id, WatchlistItem.media_id == media.id,
        WatchlistItem.season_number == body.season_number,
    ))).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail="Item already in watchlist")
    item = WatchlistItem(user_id=current_user.id, media_id=media.id, season_number=body.season_number)
    try:
        async with db.begin_nested():
            db.add(item)
            await db.flush()
    except IntegrityError:
        duplicate = (await db.execute(select(WatchlistItem.id).where(
            WatchlistItem.user_id == current_user.id, WatchlistItem.media_id == media.id,
            WatchlistItem.season_number == body.season_number,
        ))).scalar_one_or_none()
        if duplicate is None:
            raise
        raise HTTPException(status_code=409, detail="Item already in watchlist")
    await db.commit()
    from routers.lists import _push_watchlist_item
    await _push_watchlist_item(db, current_user.id, media, season_number=body.season_number)
    return {"id": item.id}


class WatchlistReorder(BaseModel):
    item_ids: list[int]


@router.put("/order")
async def reorder_watchlist(
    body: WatchlistReorder,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_or_api_key),
):
    items = (await db.execute(select(WatchlistItem).where(
        WatchlistItem.user_id == current_user.id,
    ).with_for_update())).scalars().all()
    by_id = {item.id: item for item in items}
    if len(body.item_ids) != len(by_id) or set(body.item_ids) != set(by_id):
        raise HTTPException(status_code=400, detail="Order must contain each watchlist item exactly once")
    for position, item_id in enumerate(body.item_ids, start=1):
        by_id[item_id].sort_order = position
    await db.commit()
    return {"status": "ok"}


@router.delete("/items/{item_id}")
async def remove_watchlist_entry(
    item_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_or_api_key),
):
    item = (await db.execute(select(WatchlistItem).where(
        WatchlistItem.id == item_id, WatchlistItem.user_id == current_user.id,
    ))).scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    media = await db.get(Media, item.media_id)
    season_number = item.season_number
    await db.delete(item)
    await db.commit()
    if media:
        from routers.lists import _push_watchlist_item
        await _push_watchlist_item(db, current_user.id, media, season_number=season_number, remove=True)
    return {"status": "ok"}


class WatchlistToggleRequest(BaseModel):
    media_type: MediaType
    tmdb_id: int
    title: str = ""
    poster_path: str | None = None
    release_date: str | None = None
    ensure: bool = False


@router.post("/toggle")
async def toggle_watchlist(
    body: WatchlistToggleRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_or_api_key),
):
    if body.media_type not in (MediaType.movie, MediaType.series):
        raise HTTPException(status_code=400, detail="media_type must be movie or series")

    media = await _find_media(db, body.media_type, body.tmdb_id)
    if media is None:
        if not body.title:
            raise HTTPException(status_code=400, detail="title is required to watchlist a new item")
        # Toggled from a browse/search card, where the title may have no local
        # row yet - create a minimal stub (same shape imports create) instead
        # of a live TMDB fetch; the detail page enriches it on first visit.
        media = Media(
            media_type=body.media_type,
            tmdb_id=body.tmdb_id,
            title=body.title,
            poster_path=body.poster_path,
            release_date=body.release_date,
        )
        try:
            async with db.begin_nested():
                db.add(media)
                await db.flush()
        except IntegrityError:
            # A concurrent request created the same row first - reuse it.
            media = await _find_media(db, body.media_type, body.tmdb_id)
            if media is None:
                raise HTTPException(status_code=409, detail="Could not resolve media row")

    existing = (await db.execute(
        select(WatchlistItem).where(
            WatchlistItem.user_id == current_user.id,
            WatchlistItem.media_id == media.id,
            WatchlistItem.season_number.is_(None),
        )
    )).scalar_one_or_none()

    if existing is not None:
        if body.ensure:
            return {"status": "ok", "in_watchlist": True}
        await db.delete(existing)
        await db.commit()
        from routers.lists import _push_watchlist_item
        await _push_watchlist_item(db, current_user.id, media, remove=True)
        return {"status": "ok", "in_watchlist": False}

    await ensure_watchlist_item(db, current_user.id, media.id)
    await db.commit()
    from routers.lists import _push_watchlist_item
    await _push_watchlist_item(db, current_user.id, media)
    return {"status": "ok", "in_watchlist": True}


@router.delete("")
async def remove_from_watchlist(
    media_type: str = Query(...),
    tmdb_id: int = Query(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_or_api_key),
):
    try:
        mtype = MediaType(media_type)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid media_type")

    media = await _find_media(db, mtype, tmdb_id)
    if media is not None:
        result = await db.execute(
            delete(WatchlistItem).where(
                WatchlistItem.user_id == current_user.id,
                WatchlistItem.media_id == media.id,
                WatchlistItem.season_number.is_(None),
            ).returning(WatchlistItem.id)
        )
        await db.commit()
        if result.scalar_one_or_none() is not None:
            from routers.lists import _push_watchlist_item
            await _push_watchlist_item(db, current_user.id, media, remove=True)
    return {"status": "ok", "in_watchlist": False}