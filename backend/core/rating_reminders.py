from datetime import date, datetime, timedelta, timezone

from sqlalchemy import String, and_, case, cast, func, literal, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from core.rewatch import capped_season_episode_counts
from models.base import MediaType
from models.events import WatchEvent
from models.media import Media
from models.notification import Notification
from models.rating_reminder import RatingReminder
from models.ratings import Rating
from models.show import Show
from models.users import UserSettings

RATING_REMINDER = "rating_reminder"


def show_is_caught_up(show: Show, watched: set[tuple[int | None, int | None]], today: date) -> bool:
    counts = capped_season_episode_counts(show, today=today)
    seasons = {season: count for season, count in counts.items() if season > 0 and count > 0}
    return bool(seasons) and all(
        (season, episode) in watched
        for season, count in seasons.items()
        for episode in range(1, count + 1)
    )


async def send_rating_reminders(db: AsyncSession, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    due = now - timedelta(days=1)
    rated_media = aliased(Media)
    target_key = case(
        (Media.media_type == MediaType.movie, literal("movie:") + cast(Media.id, String)),
        else_=literal("show:") + cast(Media.show_id, String),
    )
    already_reminded = select(RatingReminder.user_id).where(
        RatingReminder.user_id == WatchEvent.user_id, RatingReminder.target == target_key,
    ).exists()
    already_rated = select(Rating.id).join(rated_media, rated_media.id == Rating.media_id).where(
        Rating.user_id == WatchEvent.user_id,
        Rating.rating.is_not(None),
        Rating.season_number.is_(None),
        Rating.episode_order.is_(None),
        or_(
            and_(Media.media_type == MediaType.movie, rated_media.id == Media.id),
            and_(
                Media.media_type == MediaType.episode,
                rated_media.media_type == MediaType.series,
                or_(
                    and_(Show.tmdb_id.is_not(None), rated_media.tmdb_id == Show.tmdb_id),
                    and_(Show.tvdb_id.is_not(None), rated_media.tvdb_id == Show.tvdb_id),
                ),
            ),
        ),
    ).exists()
    candidates = (await db.execute(
        select(WatchEvent.user_id, Media.media_type, Media.id, Media.show_id, func.max(WatchEvent.watched_at))
        .join(Media, Media.id == WatchEvent.media_id)
        .outerjoin(Show, Show.id == Media.show_id)
        .join(UserSettings, UserSettings.user_id == WatchEvent.user_id)
        .where(
            UserSettings.rating_reminders.is_(True),
            WatchEvent.completed.is_(True),
            WatchEvent.watched_at >= UserSettings.rating_reminders_since,
            WatchEvent.created_at >= UserSettings.rating_reminders_since,
            or_(
                Media.media_type == MediaType.movie,
                and_(Media.media_type == MediaType.episode, Media.season_number > 0),
            ),
            ~already_reminded,
            ~already_rated,
        )
        .group_by(WatchEvent.user_id, Media.media_type, Media.id, Media.show_id)
    )).all()

    # Group episodes into a show before checking the delay: a recently watched
    # episode postpones the reminder even if an earlier one is already due.
    targets: dict[tuple[int, str, int], datetime] = {}
    for user_id, media_type, media_id, show_id, watched_at in candidates:
        if media_type == MediaType.movie:
            key = (user_id, "movie", media_id)
        elif show_id is not None:
            key = (user_id, "show", show_id)
        else:
            continue
        targets[key] = max(targets.get(key, watched_at), watched_at)

    sent = 0
    for (user_id, kind, target_id), watched_at in targets.items():
        if watched_at > due:
            continue
        target = f"{kind}:{target_id}"
        if await db.get(RatingReminder, (user_id, target)):
            continue
        if kind == "movie":
            media = await db.get(Media, target_id)
            if not media or not media.tmdb_id:
                continue
            rating_media = Media.id == media.id
            title, link = media.title, f"/movie/{media.tmdb_id}"
        else:
            show = await db.get(Show, target_id)
            if not show or not (show.tmdb_id or show.tvdb_id):
                continue
            watched = set((await db.execute(
                select(Media.season_number, Media.episode_number)
                .join(WatchEvent, WatchEvent.media_id == Media.id)
                .where(
                    WatchEvent.user_id == user_id,
                    WatchEvent.completed.is_(True),
                    Media.show_id == show.id,
                    Media.media_type == MediaType.episode,
                )
            )).all())
            if not show_is_caught_up(show, watched, now.date()):
                continue
            identities = []
            if show.tmdb_id:
                identities.append(Media.tmdb_id == show.tmdb_id)
            if show.tvdb_id:
                identities.append(Media.tvdb_id == show.tvdb_id)
            rating_media = (Media.media_type == MediaType.series) & or_(*identities)
            title = show.title
            link = f"/show/{show.tmdb_id}" if show.tmdb_id else f"/show/tvdb/{show.tvdb_id}"

        rated = (await db.execute(
            select(Rating.id).join(Media, Media.id == Rating.media_id).where(
                Rating.user_id == user_id,
                Rating.rating.is_not(None),
                Rating.season_number.is_(None),
                Rating.episode_order.is_(None),
                rating_media,
            ).limit(1)
        )).scalar_one_or_none()
        if rated is not None:
            continue
        claimed = (await db.execute(
            insert(RatingReminder).values(user_id=user_id, target=target)
            .on_conflict_do_nothing().returning(RatingReminder.user_id)
        )).scalar_one_or_none()
        if claimed is None:
            continue
        db.add(Notification(
            user_id=user_id, type=RATING_REMINDER,
            shared_media_title=title[:500], shared_media_link=link,
        ))
        sent += 1
    await db.commit()
    return sent
