from fastapi import HTTPException
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.enrichment import create_media_safely, get_or_create_tvdb_series_media
from core.identity import find_media, find_show
from models.base import MediaType, PrivacyLevel
from models.events import WatchEvent
from models.lists import List, ListItem, ListRecommendation
from models.media import Media
from models.show import Show
from models.users import User


async def resolve_recommended_media(
    db: AsyncSession, user_id: int, media_type: str, tmdb_id: int | None, tvdb_id: int | None,
) -> Media:
    kind = MediaType.movie if media_type == "movie" else MediaType.series
    media = await find_media(db, kind, tmdb_id=tmdb_id, tvdb_id=tvdb_id)
    if media:
        return media
    if kind == MediaType.series and tmdb_id is None and tvdb_id:
        media = await get_or_create_tvdb_series_media(db, tvdb_id)
        if media:
            return media
        raise HTTPException(status_code=404, detail="Show not found locally")
    from core import tmdb
    from routers.media import get_user_tmdb_key

    api_key = await get_user_tmdb_key(db, user_id)
    if kind == MediaType.movie:
        data = await tmdb.get_movie(tmdb_id, api_key=api_key)
    else:
        data = await tmdb.get_show(tmdb_id, api_key=api_key)
    title = data.get("title" if kind == MediaType.movie else "name")
    if not title:
        raise HTTPException(status_code=502, detail="The media provider returned no title")
    media, _ = await create_media_safely(
        db, tmdb_id, kind,
        title=title,
        tvdb_id=tvdb_id,
        poster_path=tmdb.poster_url(data.get("poster_path")),
        backdrop_path=tmdb.poster_url(data.get("backdrop_path"), size="w1280"),
        release_date=data.get("release_date" if kind == MediaType.movie else "first_air_date"),
        tmdb_rating=data.get("vote_average"),
        overview=data.get("overview"),
        adult=data.get("adult", False),
    )
    return media


async def has_watched(db: AsyncSession, user_id: int, media: Media) -> bool:
    if media.media_type == MediaType.movie:
        matching = Media.id == media.id
    else:
        show = await find_show(db, tmdb_id=media.tmdb_id, tvdb_id=media.tvdb_id)
        if not show:
            return False
        matching = (Media.media_type == MediaType.episode) & (Media.show_id == show.id)
    return (await db.execute(
        select(WatchEvent.id).join(Media, Media.id == WatchEvent.media_id)
        .where(WatchEvent.user_id == user_id, WatchEvent.completed.is_(True), matching).limit(1)
    )).scalar_one_or_none() is not None


async def lock_recipient(db: AsyncSession, recipient_id: int) -> None:
    await db.execute(select(User.id).where(User.id == recipient_id).with_for_update(key_share=True))


async def in_recommendation_list(db: AsyncSession, recipient_id: int, media: Media) -> bool:
    return (await db.execute(
        select(ListItem.id).join(List, List.id == ListItem.list_id).where(
            List.user_id == recipient_id,
            List.recommendation_type.is_not(None),
            ListItem.media_id == media.id,
            ListItem.season_number.is_(None),
        ).limit(1)
    )).scalar_one_or_none() is not None


async def add_recommendation(db: AsyncSession, recipient_id: int, actor_id: int, media: Media) -> ListItem:
    kind = "movie" if media.media_type == MediaType.movie else "series"
    await lock_recipient(db, recipient_id)
    lst = (await db.execute(select(List).where(
        List.user_id == recipient_id, List.recommendation_type == kind,
    ))).scalar_one_or_none()
    if not lst:
        lst = List(
            user_id=recipient_id,
            name="Movies recommended by friends" if kind == "movie" else "Shows recommended by friends",
            privacy_level=PrivacyLevel.private,
            recommendation_type=kind,
        )
        db.add(lst)
        await db.flush()
    item = (await db.execute(select(ListItem).where(
        ListItem.list_id == lst.id, ListItem.media_id == media.id, ListItem.season_number.is_(None),
    ))).scalar_one_or_none()
    if not item:
        item = ListItem(list_id=lst.id, media_id=media.id)
        db.add(item)
        await db.flush()
    if not await db.get(ListRecommendation, (item.id, actor_id)):
        db.add(ListRecommendation(item_id=item.id, user_id=actor_id))
    return item


async def remove_for_manual_watch(db: AsyncSession, user_id: int, media_ids: list[int]) -> None:
    if not media_ids:
        return
    await lock_recipient(db, user_id)
    watched = (await db.execute(select(Media).where(Media.id.in_(media_ids)))).scalars().all()
    movie_ids = [m.id for m in watched if m.media_type == MediaType.movie]
    show_ids = {m.show_id for m in watched if m.media_type == MediaType.episode and m.show_id}
    series_ids = []
    if show_ids:
        shows = (await db.execute(select(Show).where(Show.id.in_(show_ids)))).scalars().all()
        identities = [Media.tmdb_id == s.tmdb_id for s in shows if s.tmdb_id]
        identities += [Media.tvdb_id == s.tvdb_id for s in shows if s.tvdb_id]
        if identities:
            series_ids = list((await db.execute(select(Media.id).where(
                Media.media_type == MediaType.series, or_(*identities),
            ))).scalars().all())
    ids = movie_ids + series_ids
    if ids:
        await db.execute(delete(ListItem).where(
            ListItem.list_id.in_(select(List.id).where(
                List.user_id == user_id, List.recommendation_type.is_not(None),
            )),
            ListItem.media_id.in_(ids),
        ))
