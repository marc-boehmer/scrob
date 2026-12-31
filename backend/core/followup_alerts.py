"""Daily TMDB follow-up checks for watched and watchlisted titles."""

import json
import logging
from dataclasses import dataclass
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core import tmdb
from core.email_translations import normalize_email_language
from models.base import MediaType
from models.events import WatchEvent
from models.followup_alert import FollowupAlert, FollowupScan
from models.global_settings import GlobalSettings
from models.lists import List, ListItem
from models.media import Media
from models.notification import Notification
from models.show import Show
from models.users import User, UserSettings
from models.watchlist import WatchlistItem

logger = logging.getLogger("followup_alerts")
FOLLOWUP_ALERT = "followup_alert"


@dataclass(frozen=True)
class Followup:
    key: str
    title: str
    link: str
    kind: str
    number: int | None
    day: date | None


def _day(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        logger.warning("Ignoring invalid TMDB release date: %r", value)
        return None


def followup_message(
    kind: str, phase: str, number: int | None, source: str, language: str | None, day: str | None = None
) -> str:
    locale = normalize_email_language(language)
    if kind == "season":
        templates = {
            "en": ("Season {number} has been announced", "Season {number} has been released"),
            "de": ("Staffel {number} wurde angekündigt", "Staffel {number} ist erschienen"),
            "fr": ("La saison {number} a été annoncée", "La saison {number} est sortie"),
            "pt-PT": ("A temporada {number} foi anunciada", "A temporada {number} estreou"),
        }
    elif kind == "person":
        templates = {
            "en": ("A movie involving {source} has been announced", "A movie involving {source} has been released"),
            "de": ("Ein Film mit Beteiligung von {source} wurde angekündigt", "Ein Film mit Beteiligung von {source} ist erschienen"),
            "fr": ("Un film avec la participation de {source} a été annoncé", "Un film avec la participation de {source} est sorti"),
            "pt-PT": ("Um filme com a participação de {source} foi anunciado", "Um filme com a participação de {source} estreou"),
        }
    else:
        templates = {
            "en": ("A movie related to {source} has been announced", "A movie related to {source} has been released"),
            "de": ("Ein Film zu {source} wurde angekündigt", "Ein Film zu {source} ist erschienen"),
            "fr": ("Un film lié à {source} a été annoncé", "Un film lié à {source} est sorti"),
            "pt-PT": ("Um filme relacionado com {source} foi anunciado", "Um filme relacionado com {source} estreou"),
        }
    message = templates[locale][phase == "released"].format(number=number, source=source)
    return f"{message} ({day})" if day else message


def _followups(kind: str, tmdb_id: int, title: str, data: dict, collection: dict | None) -> list[Followup]:
    result = []
    if kind == "series":
        if not isinstance(data.get("seasons"), list):
            raise ValueError("TMDB show response has no seasons list")
        for season in data["seasons"]:
            number = season.get("season_number")
            if not isinstance(number, int) or isinstance(number, bool) or number <= 1:
                continue
            day = _day(season.get("air_date"))
            if season.get("air_date") and day is None:
                continue
            result.append(Followup(
                f"season:{tmdb_id}:{number}", title, f"/show/{tmdb_id}/season/{number}",
                "season", number, day,
            ))
    elif collection is not None:
        if not isinstance(collection.get("parts"), list):
            raise ValueError("TMDB collection response has no parts list")
        for part in collection["parts"]:
            part_id = part.get("id")
            part_title = part.get("title")
            if not isinstance(part_id, int) or isinstance(part_id, bool) or part_id <= 0 or part_id == tmdb_id or not part_title:
                continue
            day = _day(part.get("release_date"))
            if part.get("release_date") and day is None:
                continue
            result.append(Followup(
                f"movie:{part_id}", str(part_title), f"/movie/{part_id}",
                "movie", None, day,
            ))
    return result


async def _sources(db: AsyncSession) -> set[tuple[int, str, int, str]]:
    columns = (Media.tmdb_id, Media.title)
    watchlist = (await db.execute(
        select(WatchlistItem.user_id, Media.media_type, *columns)
        .join(Media, Media.id == WatchlistItem.media_id)
        .where(Media.tmdb_id.is_not(None), Media.media_type.in_([MediaType.movie, MediaType.series]))
    )).all()
    watched_movies = (await db.execute(
        select(WatchEvent.user_id, Media.media_type, *columns).distinct()
        .join(Media, Media.id == WatchEvent.media_id)
        .where(WatchEvent.completed.is_(True), Media.media_type == MediaType.movie, Media.tmdb_id.is_not(None))
    )).all()
    watched_shows = (await db.execute(
        select(WatchEvent.user_id, Show.tmdb_id, Show.title).distinct()
        .join(Media, Media.id == WatchEvent.media_id)
        .join(Show, Show.id == Media.show_id)
        .where(WatchEvent.completed.is_(True), Media.media_type == MediaType.episode, Show.tmdb_id.is_not(None))
    )).all()
    sources = {(user, kind.value, tmdb_id, title) for user, kind, tmdb_id, title in watchlist + watched_movies}
    sources.update((user, "series", tmdb_id, title) for user, tmdb_id, title in watched_shows)
    return sources


async def send_followup_alerts(db: AsyncSession, today: date | None = None) -> int:
    from core.email import email_enabled, send_followup_alert_email

    today = today or datetime.now(timezone.utc).date()
    sources = await _sources(db)
    if not sources:
        return 0
    users = {u.id: u for u in (await db.execute(
        select(User).where(User.id.in_({source[0] for source in sources}))
    )).scalars()}
    settings = {s.user_id: s for s in (await db.execute(
        select(UserSettings).where(UserSettings.user_id.in_(users))
    )).scalars()}
    global_key = (await db.execute(
        select(GlobalSettings.tmdb_api_key).order_by(GlobalSettings.id).limit(1)
    )).scalar_one_or_none()
    sent = 0
    for user_id, kind, tmdb_id, title in sorted(sources):
        user = users.get(user_id)
        user_settings = settings.get(user_id)
        if not user or (user_settings and not user_settings.email_watchlist_release_dates):
            continue
        api_key = (user_settings.tmdb_api_key if user_settings else None) or global_key
        if not api_key:
            logger.info("Follow-up check skipped for user %s: no TMDB API key", user_id)
            continue
        try:
            if kind == "series":
                data = await tmdb.get_show_light(tmdb_id, api_key=api_key)
                collection = None
            else:
                data = await tmdb.get_movie_light(tmdb_id, api_key=api_key)
                if "belongs_to_collection" not in data:
                    raise ValueError("TMDB movie response has no collection field")
                collection_id = (data.get("belongs_to_collection") or {}).get("id")
                collection = await tmdb.get_collection(collection_id, api_key=api_key) if collection_id else None
            followups = _followups(kind, tmdb_id, title, data, collection)
        except Exception:
            logger.exception("Could not check follow-ups for %s %s (user %s)", kind, tmdb_id, user_id)
            continue

        scan = (await db.execute(select(FollowupScan).where(
            FollowupScan.user_id == user_id, FollowupScan.media_type == kind, FollowupScan.tmdb_id == tmdb_id
        ))).scalar_one_or_none()
        if scan is None:
            scan = FollowupScan(user_id=user_id, media_type=kind, tmdb_id=tmdb_id)
            db.add(scan)
        language = user_settings.ui_language if user_settings else None
        emails = []
        for item in followups:
            state = (await db.execute(select(FollowupAlert).where(
                FollowupAlert.user_id == user_id, FollowupAlert.event_key == item.key
            ))).scalar_one_or_none()
            if state is None:
                # Do not let a newly added source suppress a release that another
                # source has been monitoring, or retain every historical entry.
                if (item.day and item.day < today
                        and (scan.checked_at is None or item.day <= scan.checked_at.date())):
                    continue
                state = FollowupAlert(user_id=user_id, event_key=item.key, announced=False, released=False)
                db.add(state)
                await db.flush()
            phase = None
            if item.day is None or item.day > today:
                if not state.announced and not state.released:
                    state.announced = True
                    phase = "announced"
            elif not state.released:
                if state.announced or item.day == today or (scan.checked_at and item.day > scan.checked_at.date()):
                    phase = "released"
                state.released = True
            if phase:
                payload = {
                    "kind": item.kind, "phase": phase, "number": item.number,
                    "source": title[:50], "day": item.day.isoformat() if item.day else None,
                }
                db.add(Notification(
                    user_id=user_id, type=FOLLOWUP_ALERT, shared_media_title=item.title[:500],
                    shared_media_link=item.link, shared_comment=json.dumps(payload, ensure_ascii=False),
                ))
                emails.append((item.title, item.link, followup_message(**payload, language=language)))
        scan.checked_at = datetime.now(timezone.utc).replace(tzinfo=None)
        await db.commit()
        for item_title, link, message in emails:
            sent += 1
            if email_enabled() and user.email_confirmed:
                try:
                    await send_followup_alert_email(user.email, item_title, link, message, language=language)
                except Exception:
                    logger.exception("Could not send follow-up email for user %s", user_id)
    return sent
