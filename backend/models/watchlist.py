from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Index, Integer, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


class WatchlistItem(Base):
    """A movie/show the user saved to watch later (or again). Existence of a
    row is the source of truth, like ShowRewatch — removed, not archived."""

    __tablename__ = "watchlist_items"
    __table_args__ = (
        Index("uq_watchlist_user_media_season", "user_id", "media_id", text("coalesce(season_number, -1)"), unique=True),
    )

    id      : Mapped[int]             = mapped_column(Integer, primary_key=True)
    user_id : Mapped[int]             = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    media_id: Mapped[int]             = mapped_column(ForeignKey("media.id", ondelete="CASCADE"), nullable=False, index=True)
    season_number: Mapped[Optional[int]] = mapped_column(Integer)
    sort_order: Mapped[int]           = mapped_column(Integer, nullable=False, default=0, server_default="0")
    note    : Mapped[Optional[str]]   = mapped_column(Text)
    added_at: Mapped[datetime]        = mapped_column(DateTime, server_default=func.now(), nullable=False)

    media: Mapped["Media"] = relationship()
