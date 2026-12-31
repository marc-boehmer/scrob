import json
import logging
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.watchlist_alerts import WATCHLIST_RELEASE, WATCHLIST_STREAMING
from core.followup_alerts import FOLLOWUP_ALERT, followup_message
from core.rating_reminders import RATING_REMINDER
from core.sequel_prompts import SEQUEL_PROMPT
from core.notifications import FRIEND_MEDIA_SHARE, FRIEND_REQUEST, clear_friend_request, email_friend_media_share, sender_media_rating
from core.friends import ACCEPTED, PENDING
from core.friend_recommendations import (
    add_recommendation, has_watched, in_recommendation_list, lock_recipient, resolve_recommended_media,
)
from db import get_db
from dependencies import get_current_user
from models.friendship import Friendship
from models.media import Media
from models.notification import Notification
from models.release_announcement import ReleaseAnnouncement
from models.users import User, UserSettings
from routers.friends import _people

router = APIRouter()

LIST_LIMIT = 30
WATCHLIST_TYPES = {WATCHLIST_RELEASE, WATCHLIST_STREAMING, FOLLOWUP_ALERT, RATING_REMINDER, SEQUEL_PROMPT}
RELEASE_ANNOUNCEMENT = "release_announcement"
logger = logging.getLogger(__name__)

GERMAN_RELEASE_ANNOUNCEMENTS = {
    "Follow movie people": (
        "Follow actors, directors and other movie people from their person pages. "
        "Scrob notifies you when a new movie credit is announced and when the movie is released. "
        "The Release dates & follow-ups setting controls these alerts.",
        "Filmschaffenden folgen",
        "Folge Schauspielern, Regisseuren und anderen Filmschaffenden auf ihren Personenseiten. "
        "Scrob benachrichtigt dich, wenn eine neue Filmbeteiligung angekündigt wird und wenn der Film erscheint. "
        "Die Einstellung für Erscheinungstermine und Fortsetzungen steuert diese Benachrichtigungen.",
    ),
    "Recommendations from friends": (
        "Friends can recommend movies and shows when sharing them with you. "
        "Find them in your private recommendation lists, dismiss titles you don't want to watch, "
        "and choose whether to add recommendations you have already watched. "
        "Titles are removed when you mark them watched in Scrob.",
        "Empfehlungen von Freunden",
        "Freunde können dir beim Teilen Filme und Serien empfehlen. "
        "Du findest sie in deinen privaten Empfehlungslisten und kannst Titel entfernen, die du nicht sehen möchtest. "
        "Bei bereits gesehenen Titeln entscheidest du, ob du sie erneut ansehen möchtest. "
        "Titel werden entfernt, wenn du sie in Scrob als gesehen markierst.",
    ),
    "Next Up now includes movie sequels": (
        "When a movie in a collection that you rated above 5 has a newer part that is already released "
        "and unwatched, it now appears in Next Up on your homepage and on the Next Up page. "
        "Use the button on its card to drop the movie, or to stop a whole collection from appearing in Next Up.",
        "Als Nächstes zeigt jetzt Film-Fortsetzungen",
        "Wenn ein Film aus einer Reihe, die du mit mehr als 5 bewertet hast, einen neueren Teil hat, der bereits "
        "erschienen und ungesehen ist, erscheint er jetzt unter Als Nächstes auf deiner Startseite und auf der Seite Als Nächstes. "
        "Mit der Schaltfläche auf der Karte kannst du den Film abbrechen oder eine ganze Reihe von Als Nächstes ausschließen.",
    ),
    "Hide individual shows from Next Up on your homepage": (
        "Use the hide button on a show in the Next Up page to remove it from the homepage "
        "Next Up section only. It stays on the Next Up page, where you can show it on the homepage again.",
        "Einzelne Serien unter „Als Nächstes“ auf der Startseite ausblenden",
        "Mit der Ausblenden-Schaltfläche einer Serie auf der Seite Als Nächstes entfernst du sie nur aus dem "
        "Bereich Als Nächstes auf der Startseite. Sie bleibt auf der Seite Als Nächstes, wo du sie wieder "
        "auf der Startseite anzeigen kannst.",
    ),
    "Choose whether Next Up appears on your homepage": (
        "You can now hide Next Up on your homepage in Display Settings. "
        "The Next Up page remains available from Settings.",
        "Als Nächstes auf der Startseite ein- oder ausblenden",
        "Du kannst Als Nächstes jetzt in den Anzeigeeinstellungen auf deiner Startseite "
        "ausblenden. Die Seite Als Nächstes bleibt über die Einstellungen erreichbar.",
    ),
    "Release notes are now in Scrob": (
        "Scrob now has in-app release announcements. When a new version is deployed, "
        "you can read what's changed by opening its notification from the bell menu.",
        "Versionshinweise direkt in Scrob",
        "Scrob zeigt Versionshinweise jetzt direkt in der App. Wenn eine neue Version "
        "veröffentlicht wird, kannst du die Änderungen über die Benachrichtigung im Glockenmenü lesen.",
    ),
    "Filter by a range of release years": (
        "The Year filter now lets you type a From and To year to select a whole time span "
        "at once, for example 1990 to 1999. You can still pick individual years too.",
        "Nach einem Zeitraum von Veröffentlichungsjahren filtern",
        "Im Jahresfilter kannst du jetzt ein Start- und ein Endjahr eingeben, um einen "
        "ganzen Zeitraum auszuwählen, zum Beispiel 1990 bis 1999. Einzelne Jahre kannst "
        "du weiterhin ebenfalls auswählen.",
    ),
    "Translations, saved filters, statistics and richer item pages": (
        "Scrob can now be shown in French and Portuguese (choose it in Profile Settings). "
        "The Explore filters gained saved filters, excluding genres or languages and a "
        "my-rating filter. There are new statistics pages, and movie and show pages now "
        "show watch stats, release status and where to watch.",
        "Übersetzungen, gespeicherte Filter, Statistiken und ausführlichere Detailseiten",
        "Scrob lässt sich jetzt auf Französisch und Portugiesisch anzeigen "
        "(auswählbar in den Profileinstellungen). Die Entdecken-Filter können jetzt "
        "gespeichert werden; außerdem kannst du Genres oder Sprachen ausschließen "
        "und nach deiner eigenen Bewertung filtern. Es gibt neue Statistikseiten. "
        "Film- und Serienseiten zeigen jetzt Wiedergabestatistiken, den "
        "Veröffentlichungsstatus und wo du den jeweiligen Titel ansehen kannst.",
    ),
    "Language setting moved, safer email changes": (
        "The interface language now lives in Profile Settings under Interface language. "
        "Changing your email address now sends a confirmation link to the new address, "
        "and the address only changes once you confirm it. Your Watchlist, friends and "
        "privacy settings work as before.",
        "Spracheinstellung verschoben, sicherere E-Mail-Änderungen",
        "Die Sprache der Oberfläche findest du jetzt in den Profileinstellungen unter "
        "„Sprache der Oberfläche“. Beim Ändern deiner E-Mail-Adresse wird ein "
        "Bestätigungslink an die neue Adresse gesendet. Die Adresse wird erst nach "
        "deiner Bestätigung geändert. Deine Watchlist, Freunde und "
        "Datenschutzeinstellungen funktionieren weiterhin wie bisher.",
    ),
    "German interface translation": (
        "Scrob is now available in German. Choose Deutsch under "
        "Profile Settings -> Interface language.",
        "Deutsche Oberfläche",
        "Scrob ist jetzt auf Deutsch verfügbar. Wähle „Deutsch“ in den Profileinstellungen "
        "unter „Sprache der Oberfläche“.",
    ),
    "New season and movie follow-up alerts": (
        "Scrob now notifies you about upcoming and released seasons of watched or "
        "watchlisted shows, and movies in the same TMDB collection as watched or "
        "watchlisted movies. The Release dates notification setting controls these alerts.",
        "Benachrichtigungen zu neuen Staffeln und Filmfortsetzungen",
        "Scrob benachrichtigt dich jetzt über kommende und erschienene Staffeln von "
        "gesehenen Serien oder Serien auf deiner Watchlist sowie über Filme in derselben "
        "TMDB-Filmreihe wie gesehene Filme oder Filme auf deiner Watchlist. Die "
        "Benachrichtigungseinstellung für Erscheinungstermine steuert diese Hinweise.",
    ),
}


def _localize_release_announcement(user_locale: str | None, title: str, body: str) -> tuple[str, str]:
    if (user_locale or "").split("-", 1)[0].lower() != "de":
        return title, body

    sections = body.split("\n\n")
    entry = GERMAN_RELEASE_ANNOUNCEMENTS.get(title)
    if entry and sections[0] == entry[0]:
        title, sections[0] = entry[1], entry[2]
    for i in range(1, len(sections)):
        for original_title, (original_body, translated_title, translated_body) in GERMAN_RELEASE_ANNOUNCEMENTS.items():
            if sections[i] == f"{original_title}: {original_body}":
                sections[i] = f"{translated_title}: {translated_body}"
                break
    return title, "\n\n".join(sections)


class MediaShareRequest(BaseModel):
    recipient_ids: list[int] = Field(min_length=1, max_length=20)
    media_type: Literal["movie", "series"]
    title: str = Field(min_length=1, max_length=500)
    tmdb_id: int | None = Field(default=None, gt=0)
    tvdb_id: int | None = Field(default=None, gt=0)
    comment: str | None = Field(default=None, max_length=500)
    recommend: bool = False

    @field_validator("recipient_ids")
    @classmethod
    def unique_positive_recipients(cls, ids: list[int]) -> list[int]:
        if any(user_id <= 0 for user_id in ids) or len(set(ids)) != len(ids):
            raise ValueError("Recipient IDs must be unique positive integers.")
        return ids

    @field_validator("title")
    @classmethod
    def non_blank_title(cls, title: str) -> str:
        title = title.strip()
        if not title:
            raise ValueError("Title cannot be blank.")
        return title

    @field_validator("comment")
    @classmethod
    def blank_comment_is_none(cls, comment: str | None) -> str | None:
        return (comment or "").strip() or None

    @model_validator(mode="after")
    def valid_media_identity(self):
        if self.media_type == "movie" and self.tmdb_id is None:
            raise ValueError("Movies require a TMDB ID.")
        if self.media_type == "series" and self.tmdb_id is None and self.tvdb_id is None:
            raise ValueError("Shows require a TMDB or TVDB ID.")
        return self


def _media_link(media: Media, season_number: int | None) -> str | None:
    if media.media_type == "movie":
        return f"/movie/{media.tmdb_id}" if media.tmdb_id else None
    show = media.show if media.media_type == "episode" else media
    if not show or not (show.tmdb_id or show.tvdb_id):
        return None
    base = f"/show/{show.tmdb_id}" if show.tmdb_id else f"/show/tvdb/{show.tvdb_id}"
    if media.media_type == "episode" and media.season_number is not None and media.episode_number is not None:
        return f"{base}/season/{media.season_number}/{media.episode_number}"
    if season_number is not None:
        return f"{base}/season/{season_number}"
    return base


def _notification_media(notification: Notification, media: Media | None) -> dict | None:
    if media:
        return {
            "title": (media.show.title if media.media_type == "episode" and media.show else media.title),
            "type": media.media_type.value if hasattr(media.media_type, "value") else media.media_type,
            "season_number": notification.season_number if notification.season_number is not None else media.season_number,
            "episode_number": media.episode_number,
            "link": _media_link(media, notification.season_number),
        }
    if notification.shared_media_title and notification.shared_media_link:
        return {
            "title": notification.shared_media_title,
            "type": "shared",
            "season_number": None,
            "episode_number": None,
            "link": notification.shared_media_link,
        }
    return None


async def _unread_count(db: AsyncSession, user_id: int) -> int:
    return (await db.execute(
        select(func.count(Notification.id)).where(Notification.user_id == user_id, Notification.is_read.is_(False))
    )).scalar_one()


@router.get("")
async def list_notifications(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    settings = (await db.execute(
        select(UserSettings).where(UserSettings.user_id == current_user.id)
    )).scalar_one_or_none()
    ui_locale = settings.ui_language if settings else None
    rows = (await db.execute(
        select(Notification)
        .where(Notification.user_id == current_user.id)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(LIST_LIMIT)
    )).scalars().all()

    people = await _people(db, list({n.actor_id for n in rows if n.actor_id}))
    media_ids = [n.media_id for n in rows if n.media_id]
    media = {}
    if media_ids:
        media = {m.id: m for m in (await db.execute(select(Media).options(selectinload(Media.show)).where(Media.id.in_(media_ids)))).scalars().all()}

    announcement_ids = [n.release_announcement_id for n in rows if n.release_announcement_id]
    announcements = {}
    if announcement_ids:
        announcements = {
            announcement.id: announcement
            for announcement in (await db.execute(
                select(ReleaseAnnouncement).where(ReleaseAnnouncement.id.in_(announcement_ids))
            )).scalars().all()
        }

    items = []
    for n in rows:
        actor = people.get(n.actor_id) if n.actor_id else None
        if not actor and n.type not in WATCHLIST_TYPES and n.type != RELEASE_ANNOUNCEMENT:
            continue
        m = media.get(n.media_id) if n.media_id else None
        announcement = announcements.get(n.release_announcement_id)
        announcement_title = announcement.title if announcement else None
        announcement_body = announcement.body if announcement else None
        if announcement_title is not None and announcement_body is not None:
            announcement_title, announcement_body = _localize_release_announcement(
                ui_locale, announcement_title, announcement_body
            )
        comment = n.shared_comment
        if n.type == FOLLOWUP_ALERT and comment:
            try:
                payload = json.loads(comment)
                comment = followup_message(**payload, language=ui_locale)
            except (ValueError, TypeError, KeyError):
                logger.exception("Invalid follow-up notification %s", n.id)
                comment = None
        items.append({
            "id": n.id,
            "type": n.type,
            "is_read": n.is_read,
            "created_at": n.created_at.isoformat(),
            "actor": actor,
            "rating": n.rating,
            "comment": comment,
            "media": _notification_media(n, m),
            "announcement": {
                "version": announcement.version,
                "title": announcement_title,
                "body": announcement_body,
            } if announcement else None,
        })
    return {"notifications": items, "unread_count": await _unread_count(db, current_user.id)}


@router.post("/share")
async def share_media(
    body: MediaShareRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if current_user.id in body.recipient_ids:
        raise HTTPException(status_code=400, detail="You cannot share a title with yourself.")

    friendships = (await db.execute(
        select(Friendship).where(
            Friendship.status == "accepted",
            or_(
                and_(
                    Friendship.requester_id == current_user.id,
                    Friendship.addressee_id.in_(body.recipient_ids),
                ),
                and_(
                    Friendship.addressee_id == current_user.id,
                    Friendship.requester_id.in_(body.recipient_ids),
                ),
            ),
        )
    )).scalars().all()
    accepted_ids = {
        f.addressee_id if f.requester_id == current_user.id else f.requester_id
        for f in friendships
    }
    if accepted_ids != set(body.recipient_ids):
        raise HTTPException(status_code=403, detail="You can only share titles with accepted friends.")

    if body.media_type == "movie":
        link = f"/movie/{body.tmdb_id}"
    elif body.tmdb_id is not None:
        link = f"/show/{body.tmdb_id}"
    else:
        link = f"/show/tvdb/{body.tvdb_id}"

    rating = await sender_media_rating(db, current_user.id, body.media_type, body.tmdb_id, body.tvdb_id)
    media = None
    if body.recommend:
        media = await resolve_recommended_media(db, current_user.id, body.media_type, body.tmdb_id, body.tvdb_id)
    for recipient_id in sorted(body.recipient_ids):
        note_type = FRIEND_MEDIA_SHARE
        if media:
            await lock_recipient(db, recipient_id)
            if await in_recommendation_list(db, recipient_id, media) or not await has_watched(db, recipient_id, media):
                await add_recommendation(db, recipient_id, current_user.id, media)
                note_type = "friend_recommendation"
            else:
                note_type = "friend_rewatch"
        db.add(Notification(
            user_id=recipient_id,
            actor_id=current_user.id,
            type=note_type,
            media_id=media.id if media else None,
            shared_media_title=body.title,
            shared_media_link=link,
            shared_comment=body.comment,
            rating=rating,
        ))
    await db.commit()
    for recipient_id in body.recipient_ids:
        await email_friend_media_share(db, current_user.id, recipient_id, body.title, link, rating, body.comment)
    return {"sent": len(body.recipient_ids)}


async def _respond_to_friend_request(notification_id: int, current_user: User, db: AsyncSession, accept: bool):
    note = (await db.execute(select(Notification).where(
        Notification.id == notification_id, Notification.user_id == current_user.id,
        Notification.type == FRIEND_REQUEST,
    ).with_for_update())).scalar_one_or_none()
    if note is None or note.actor_id is None:
        raise HTTPException(status_code=404, detail="Friend request not found")
    conditions = (
        Friendship.requester_id == note.actor_id,
        Friendship.addressee_id == current_user.id,
        Friendship.status == PENDING,
    )
    statement = update(Friendship).where(*conditions).values(status=ACCEPTED) if accept else delete(Friendship).where(*conditions)
    result = await db.execute(statement.returning(Friendship.id))
    if result.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Friend request not found")
    await clear_friend_request(db, note.actor_id, current_user.id)
    await db.commit()
    return {"status": "friends" if accept else "none"}


@router.post("/{notification_id}/friend-request")
async def accept_notification_friend_request(
    notification_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await _respond_to_friend_request(notification_id, current_user, db, True)


@router.delete("/{notification_id}/friend-request")
async def decline_notification_friend_request(
    notification_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await _respond_to_friend_request(notification_id, current_user, db, False)


@router.post("/{notification_id}/recommendation")
async def accept_rewatch_recommendation(
    notification_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await lock_recipient(db, current_user.id)
    note = (await db.execute(select(Notification).where(
        Notification.id == notification_id, Notification.user_id == current_user.id,
        Notification.type == "friend_rewatch",
    ).with_for_update())).scalar_one_or_none()
    if not note or not note.actor_id or not note.media_id:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    media = await db.get(Media, note.media_id)
    if not media:
        raise HTTPException(status_code=404, detail="Media not found")
    pending = (await db.execute(select(Notification).where(
        Notification.user_id == current_user.id, Notification.media_id == media.id,
        Notification.type == "friend_rewatch",
    ).with_for_update())).scalars().all()
    item = None
    for recommendation in pending:
        if recommendation.actor_id:
            item = await add_recommendation(db, current_user.id, recommendation.actor_id, media)
            recommendation.type = "friend_recommendation"
    if item is None:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    note.is_read = True
    await db.commit()
    return {"list_id": item.list_id}


@router.delete("/{notification_id}/recommendation")
async def decline_rewatch_recommendation(
    notification_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(delete(Notification).where(
        Notification.id == notification_id, Notification.user_id == current_user.id,
        Notification.type == "friend_rewatch",
    ).returning(Notification.id))
    if result.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    await db.commit()
    return {"status": "dismissed"}


@router.delete("/{notification_id}/sequel")
async def dismiss_sequel_prompt(
    notification_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(delete(Notification).where(
        Notification.id == notification_id, Notification.user_id == current_user.id,
        Notification.type == SEQUEL_PROMPT,
    ).returning(Notification.id))
    if result.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Suggestion not found")
    await db.commit()
    return {"status": "dismissed"}


@router.post("/{notification_id}/sequel")
async def accept_sequel_prompt(
    notification_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from core.enrichment import create_media_safely
    from models.base import MediaType
    from routers.watchlist import _find_media, ensure_watchlist_item

    note = (await db.execute(select(Notification).where(
        Notification.id == notification_id, Notification.user_id == current_user.id,
        Notification.type == SEQUEL_PROMPT,
    ).with_for_update())).scalar_one_or_none()
    if note is None:
        raise HTTPException(status_code=404, detail="Suggestion not found")
    match = re.fullmatch(r"/movie/([1-9]\d*)", note.shared_media_link or "")
    if not match or not note.shared_media_title:
        raise HTTPException(status_code=400, detail="Invalid suggestion")
    tmdb_id = int(match.group(1))
    media = await _find_media(db, MediaType.movie, tmdb_id)
    if media is None:
        media, _ = await create_media_safely(db, tmdb_id, MediaType.movie, title=note.shared_media_title)
    await ensure_watchlist_item(db, current_user.id, media.id)
    await db.delete(note)
    await db.commit()
    from routers.lists import _push_watchlist_item
    await _push_watchlist_item(db, current_user.id, media)
    return {"status": "added"}


@router.get("/share-rating")
async def share_rating(
    media_type: Literal["movie", "series"],
    tmdb_id: int | None = None,
    tvdb_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if tmdb_id is None and tvdb_id is None:
        raise HTTPException(status_code=400, detail="A TMDB or TVDB ID is required.")
    return {"rating": await sender_media_rating(db, current_user.id, media_type, tmdb_id, tvdb_id)}


@router.get("/unread-count")
async def unread_count(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return {"unread_count": await _unread_count(db, current_user.id)}


@router.post("/read-all")
async def mark_all_read(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await db.execute(
        update(Notification)
        .where(Notification.user_id == current_user.id, Notification.is_read.is_(False))
        .values(is_read=True)
    )
    await db.commit()
    return {"unread_count": 0}


@router.delete("")
async def clear_all(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await db.execute(delete(Notification).where(Notification.user_id == current_user.id))
    await db.commit()
    return {"unread_count": 0}


@router.post("/{notification_id}/read")
async def mark_read(notification_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await db.execute(
        update(Notification)
        .where(Notification.id == notification_id, Notification.user_id == current_user.id)
        .values(is_read=True)
    )
    await db.commit()
    return {"unread_count": await _unread_count(db, current_user.id)}
