from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class PersonFollow(Base):
    __tablename__ = "person_follows"
    __table_args__ = (UniqueConstraint("user_id", "person_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    person_id: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    followed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)


class PersonMovieState(Base):
    __tablename__ = "person_movie_states"
    __table_args__ = (UniqueConstraint("follow_id", "movie_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    follow_id: Mapped[int] = mapped_column(ForeignKey("person_follows.id", ondelete="CASCADE"), nullable=False)
    movie_id: Mapped[int] = mapped_column(Integer, nullable=False)
    announced: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    released: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
