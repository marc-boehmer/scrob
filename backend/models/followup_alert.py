from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class FollowupScan(Base):
    __tablename__ = "followup_scans"
    __table_args__ = (UniqueConstraint("user_id", "media_type", "tmdb_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    media_type: Mapped[str] = mapped_column(String(10), nullable=False)
    tmdb_id: Mapped[int] = mapped_column(Integer, nullable=False)
    checked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class FollowupAlert(Base):
    __tablename__ = "followup_alerts"
    __table_args__ = (UniqueConstraint("user_id", "event_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    event_key: Mapped[str] = mapped_column(String(100), nullable=False)
    announced: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    released: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
