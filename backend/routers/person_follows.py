import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core import tmdb
from core.person_alerts import movie_credits
from db import get_db
from dependencies import get_current_user
from models.person_follow import PersonFollow, PersonMovieState
from models.users import User
from routers.media import check_tmdb_key, get_user_tmdb_key

router = APIRouter()
logger = logging.getLogger(__name__)


@router.put("/{person_id}")
async def follow_person(
    person_id: int = Path(gt=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user_id = current_user.id
    existing = (await db.execute(select(PersonFollow.id).where(
        PersonFollow.user_id == user_id, PersonFollow.person_id == person_id
    ))).scalar_one_or_none()
    if existing is not None:
        return {"following": True}
    key = await get_user_tmdb_key(db, user_id)
    if not check_tmdb_key(key):
        raise HTTPException(status_code=400, detail="TMDB API key not configured")
    try:
        data = await tmdb.get_person(person_id, api_key=key, cache_ttl=None)
        name = data.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("TMDB person response has no name")
        movies = movie_credits(data)
    except Exception as exc:
        logger.exception("Could not initialize follow for TMDB person %s", person_id)
        raise HTTPException(status_code=502, detail="Could not load person credits from TMDB") from exc

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    follow = PersonFollow(user_id=user_id, person_id=person_id, name=name[:500], followed_at=now)
    db.add(follow)
    try:
        await db.flush()
        db.add_all([
            PersonMovieState(
                follow_id=follow.id, movie_id=movie_id, announced=True,
                released=day is not None and day <= now.date(),
            )
            for movie_id, (_, day, _) in movies.items()
        ])
        await db.commit()
    except IntegrityError:
        await db.rollback()
        existing = (await db.execute(select(PersonFollow.id).where(
            PersonFollow.user_id == user_id, PersonFollow.person_id == person_id
        ))).scalar_one_or_none()
        if existing is None:
            raise
    return {"following": True}


@router.delete("/{person_id}")
async def unfollow_person(
    person_id: int = Path(gt=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(delete(PersonFollow).where(
        PersonFollow.user_id == current_user.id, PersonFollow.person_id == person_id
    ))
    await db.commit()
    return {"following": False}
