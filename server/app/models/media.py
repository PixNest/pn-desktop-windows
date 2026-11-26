from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy import Enum as SqlEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.utils.id import new_id
from app.utils.time import utc_now

if TYPE_CHECKING:  # pragma: no cover
    from app.models.album import AlbumMedia
    from app.models.device import Device
    from app.models.session import BackupSession
    from app.models.user import User


class MediaType(str, Enum):
    photo = "photo"
    video = "video"


class BackupStatus(str, Enum):
    pending = "pending"
    in_progress = "in_progress"
    completed = "completed"
    failed = "failed"
    skipped = "skipped"


class MediaItem(Base):
    __tablename__ = "media_items"
    __table_args__ = (
        UniqueConstraint("user_id", "content_hash", name="uq_media_user_content_hash"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    device_id: Mapped[str] = mapped_column(String(36), ForeignKey("devices.id"), nullable=False)
    session_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("backup_sessions.id"))
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    original_path: Mapped[str | None] = mapped_column(String(500))
    server_path: Mapped[str] = mapped_column(String(500), nullable=False)
    file_extension: Mapped[str] = mapped_column(String(20), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    created_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    original_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_modified_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    media_type: Mapped[MediaType] = mapped_column(SqlEnum(MediaType), default=MediaType.photo)
    description: Mapped[str | None] = mapped_column(String(1024))
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[BackupStatus] = mapped_column(
        SqlEnum(BackupStatus), default=BackupStatus.pending
    )
    error_message: Mapped[str | None] = mapped_column(String(500))
    thumbnail_path: Mapped[str | None] = mapped_column(String(500))
    is_favorite: Mapped[bool] = mapped_column(default=False)
    is_encrypted: Mapped[bool] = mapped_column(default=False)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    folder_name: Mapped[str | None] = mapped_column(String(255))

    user: Mapped["User"] = relationship(back_populates="media_items")
    device: Mapped["Device"] = relationship(back_populates="media_items")
    session: Mapped["BackupSession"] = relationship(back_populates="items")
    album_links: Mapped[list["AlbumMedia"]] = relationship(
        "AlbumMedia", back_populates="media", cascade="all, delete-orphan"
    )
