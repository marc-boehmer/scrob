"""Movie credit alerts for followed TMDB people."""

import json
import logging
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core import tmdb
from core.followup_alerts import FOLLOWUP_ALERT, _day, followup_message
from models.global_settings import GlobalSettings
from models.notification import Notification
from models.person_follow import PersonFollow, PersonMovieState
from models.users import User, UserSettings

logger = logging.getLogger(__name__)


def movie_credits(data: dict) -> dict[int, tuple[str, date | None, bool]]:
    credits = data.get("combined_credits")
    if not isinstance(credits, dict) or not all(isinstance(credits.get(k), list) for k in ("cast", "crew")):
        raise ValueError("TMDB person response has no combined credits")
    movies = {}
    for credit in credits["cast"] + credits["crew"]:
        if not isinstance(credit, dict) or credit.get("media_type") != "movie":
            continue
        movie_id, title = credit.get("id"), credit.get("title")
        if not isinstance(movie_id, int) or isinstance(movie_id, bool) or movie_id <= 0:
            continue
        title = title.strip() if isinstance(title, str) else ""
        raw_day = credit.get("release_date")
        day = _day(raw_day)
        valid = not raw_day or day is not None
        previous = movies.get(movie_id)
        if previous is None or (bool(title), valid, day is not None) > (bool(previous[0]), previous[2], previous[1] is not None):
            movies[movie_id] = (title, day, valid)
    return movies


async def send_person_alerts(db: AsyncSession, today: date | None = None) -> int:
    from core.email import email_enabled, send_followup_alert_email

    today = today or datetime.now(timezone.utc).date()
    follows = (await db.execute(select(PersonFollow.id))).scalars().all()
    global_key = (await db.execute(select(GlobalSettings.tmdb_api_key).order_by(GlobalSettings.id).limit(1))).scalar_one_or_none()
    sent = 0
    for follow_id in follows:
        follow = (await db.execute(select(PersonFollow).where(PersonFollow.id == follow_id).with_for_update())).scalar_one_or_none()
        if follow is None:
            await db.rollback()
            continue
        user = await db.get(User, follow.user_id)
        settings = (await db.execute(select(UserSettings).where(UserSettings.user_id == follow.user_id))).scalar_one_or_none()
        if not user or (settings and not settings.email_watchlist_release_dates):
            await db.rollback()
            continue
        key = (settings.tmdb_api_key if settings else None) or global_key
        if not key and not tmdb.settings.tmdb_api_key:
            logger.info("Person alert check skipped for user %s: no TMDB API key", follow.user_id)
            await db.rollback()
            continue
        try:
            data = await tmdb.get_person(follow.person_id, api_key=key)
            movies = movie_credits(data)
        except Exception:
            logger.exception("Could not check person %s for user %s", follow.person_id, follow.user_id)
            await db.rollback()
            continue
        states = {s.movie_id: s for s in (await db.execute(
            select(PersonMovieState).where(PersonMovieState.follow_id == follow.id)
        )).scalars()}
        emails = []
        language = settings.ui_language if settings else None
        for movie_id, (title, day, valid) in movies.items():
            if not title or not valid:
                continue
            state = states.get(movie_id)
            if state is None:
                state = PersonMovieState(follow_id=follow.id, movie_id=movie_id, announced=False, released=False)
                db.add(state)
            phase = None
            if day is None or day > today:
                if not state.announced and not state.released:
                    state.announced = True
                    phase = "announced"
            elif not state.released:
                if state.announced or day >= follow.followed_at.date():
                    phase = "released"
                state.released = True
            if phase:
                payload = {
                    "kind": "person", "phase": phase, "number": None,
                    "source": follow.name[:50], "day": day.isoformat() if day else None,
                }
                link = f"/movie/{movie_id}"
                db.add(Notification(
                    user_id=follow.user_id, type=FOLLOWUP_ALERT, shared_media_title=title[:500],
                    shared_media_link=link, shared_comment=json.dumps(payload, ensure_ascii=False),
                ))
                emails.append((title, link, followup_message(**payload, language=language)))
        email, email_confirmed, user_id = user.email, user.email_confirmed, user.id
        await db.commit()
        for title, link, message in emails:
            sent += 1
            if email_enabled() and email_confirmed:
                try:
                    await send_followup_alert_email(email, title, link, message, language=language)
                except Exception:
                    logger.exception("Could not send person alert email for user %s", user_id)
    return sent
