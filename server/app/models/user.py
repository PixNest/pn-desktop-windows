from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.utils.id import new_id
from app.utils.time import utc_now

if TYPE_CHECKING:  # pragma: no cover - imported only for type checking
    from app.models.device import Device
    from app.models.media import MediaItem
    from app.models.session import BackupSession
    from app.models.token import RefreshToken


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    last_login_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    is_active: Mapped[bool] = mapped_column(default=True)
    host_identifier: Mapped[str | None] = mapped_column(String(100))
    host_bound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    primary_device_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("devices.id"))
    preferences: Mapped[dict] = mapped_column(JSON, default=dict)

    devices: Mapped[list["Device"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        foreign_keys="Device.user_id",
    )
    primary_device: Mapped["Device | None"] = relationship(
        "Device",
        foreign_keys=[primary_device_id],
        post_update=True,
    )
    backup_sessions: Mapped[list["BackupSession"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    media_items: Mapped[list["MediaItem"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    refresh_tokens: Mapped[list["RefreshToken"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
