from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.utils.id import new_id
from app.utils.time import utc_now

if TYPE_CHECKING:  # pragma: no cover
    from app.models.media import MediaItem


class Album(Base):
    __tablename__ = "albums"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    cover_media_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("media_items.id"))
    is_archived: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    media_items: Mapped[list["AlbumMedia"]] = relationship(
        "AlbumMedia", back_populates="album", cascade="all, delete-orphan"
    )


class AlbumMedia(Base):
    __tablename__ = "album_media"
    __table_args__ = (
        UniqueConstraint("album_id", "media_id", name="uq_album_media_unique"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    album_id: Mapped[str] = mapped_column(String(36), ForeignKey("albums.id"), nullable=False)
    media_id: Mapped[str] = mapped_column(String(36), ForeignKey("media_items.id"), nullable=False)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    album: Mapped["Album"] = relationship("Album", back_populates="media_items")
    media: Mapped["MediaItem"] = relationship("MediaItem", back_populates="album_links")
