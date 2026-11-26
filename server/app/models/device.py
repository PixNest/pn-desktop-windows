from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import JSON, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.utils.id import new_id
from app.utils.time import utc_now

if TYPE_CHECKING:  # pragma: no cover
    from app.models.media import MediaItem
    from app.models.session import BackupSession
    from app.models.user import User


class DeviceRole(StrEnum):
    client = "client"
    host = "host"


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    device_name: Mapped[str] = mapped_column(String(100), nullable=False)
    device_model: Mapped[str] = mapped_column(String(100), nullable=False)
    device_identifier: Mapped[str | None] = mapped_column(String(100))
    nickname: Mapped[str | None] = mapped_column(String(100))
    api_key: Mapped[str | None] = mapped_column(String(100))
    registered_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    is_active: Mapped[bool] = mapped_column(default=True)
    is_trusted: Mapped[bool] = mapped_column(default=True)
    role: Mapped[str] = mapped_column(String(20), default=DeviceRole.client.value)
    host_address: Mapped[str | None] = mapped_column(String(255))
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    is_deleted: Mapped[bool] = mapped_column(default=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped["User"] = relationship(back_populates="devices", foreign_keys=[user_id])
    media_items: Mapped[list["MediaItem"]] = relationship(
        back_populates="device", cascade="all, delete-orphan"
    )
    sessions: Mapped[list["BackupSession"]] = relationship(
        back_populates="device", cascade="all, delete-orphan"
    )

    def touch(self) -> None:
        self.last_seen = utc_now()
