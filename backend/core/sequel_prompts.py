"""Suggest the next collection movie after a newly recorded watch."""

import logging
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core import tmdb
from models.base import MediaType
from models.events import WatchEvent
from models.global_settings import GlobalSettings
from models.media import Media
from models.notification import Notification
from models.users import UserSettings
from models.watchlist import WatchlistItem

logger = logging.getLogger(__name__)
SEQUEL_PROMPT = "sequel_prompt"


def next_movie(parts: list, source_id: int) -> dict | None:
    dated = []
    for part in parts:
        if not isinstance(part, dict):
            continue
        movie_id, title = part.get("id"), part.get("title")
        if not isinstance(movie_id, int) or isinstance(movie_id, bool) or movie_id <= 0 or not title:
            continue
        try:
            release = date.fromisoformat(part.get("release_date") or "")
        except (ValueError, TypeError):
            continue
        dated.append((release, movie_id, part))
    dated.sort(key=lambda item: (item[0], item[1]))
    for index, (_, movie_id, _) in enumerate(dated):
        if movie_id == source_id and index + 1 < len(dated):
            return dated[index + 1][2]
    return None


async def send_sequel_prompts(db: AsyncSession) -> int:
    global_key = (await db.execute(
        select(GlobalSettings.tmdb_api_key).order_by(GlobalSettings.id).limit(1)
    )).scalar_one_or_none()
    query = (
        select(WatchEvent, Media, UserSettings)
        .join(Media, Media.id == WatchEvent.media_id)
        .outerjoin(UserSettings, UserSettings.user_id == WatchEvent.user_id)
        .where(
            WatchEvent.completed.is_(True),
            WatchEvent.sequel_prompt_processed.is_(False),
            Media.media_type == MediaType.movie,
        )
        .order_by(WatchEvent.id)
        .limit(100)
        .with_for_update(skip_locked=True, of=WatchEvent)
    )
    if not global_key:
        query = query.where(UserSettings.tmdb_api_key.is_not(None), UserSettings.tmdb_api_key != "")
    rows = (await db.execute(query)).all()
    sent = 0
    for event, media, settings in rows:
        # History imports should not turn old plays into new suggestions.
        if not media.tmdb_id or not event.watched_at or event.watched_at < event.created_at - timedelta(days=1):
            event.sequel_prompt_processed = True
            continue
        api_key = (settings.tmdb_api_key if settings else None) or global_key
        try:
            data = await tmdb.get_movie_light(media.tmdb_id, api_key=api_key)
            if "belongs_to_collection" not in data:
                raise ValueError("TMDB movie response has no collection field")
            collection_id = (data["belongs_to_collection"] or {}).get("id")
            if collection_id:
                collection = await tmdb.get_collection(collection_id, api_key=api_key)
                parts = collection.get("parts")
                if not isinstance(parts, list):
                    raise ValueError("TMDB collection response has no parts list")
                sequel = next_movie(parts, media.tmdb_id)
            else:
                sequel = None
        except Exception:
            logger.exception("Could not check collection for watch event %s", event.id)
            continue
        event.sequel_prompt_processed = True
        if not sequel:
            continue
        target_id = sequel["id"]
        watched = (await db.execute(
            select(WatchEvent.id).join(Media, Media.id == WatchEvent.media_id).where(
                WatchEvent.user_id == event.user_id, WatchEvent.completed.is_(True),
                Media.media_type == MediaType.movie, Media.tmdb_id == target_id,
            ).limit(1)
        )).first()
        listed = (await db.execute(
            select(WatchlistItem.id).join(Media, Media.id == WatchlistItem.media_id).where(
                WatchlistItem.user_id == event.user_id, Media.media_type == MediaType.movie, Media.tmdb_id == target_id,
            ).limit(1)
        )).first()
        link = f"/movie/{target_id}"
        pending = (await db.execute(select(Notification.id).where(
            Notification.user_id == event.user_id, Notification.type == SEQUEL_PROMPT,
            Notification.shared_media_link == link,
        ).limit(1))).first()
        if watched or listed or pending:
            continue
        db.add(Notification(
            user_id=event.user_id, type=SEQUEL_PROMPT,
            shared_media_title=str(sequel["title"])[:500], shared_media_link=link,
            shared_comment=media.title[:500],
        ))
        sent += 1
    await db.commit()
    return sent
