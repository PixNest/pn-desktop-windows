from __future__ import annotations
from datetime import datetime
from enum import Enum
from sqlalchemy import DateTime, Integer, String
from sqlalchemy import Enum as SqlEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base
from app.utils.id import new_id
from app.utils.time import utc_now


class DriveStatus(str, Enum):
    connected = "connected"
    disconnected = "disconnected"
    indexing = "indexing"


class IndexedDrive(Base):
    __tablename__ = "indexed_drives"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    path: Mapped[str] = mapped_column(String(500), nullable=False, unique=True)
    status: Mapped[DriveStatus] = mapped_column(SqlEnum(DriveStatus), default=DriveStatus.disconnected)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    last_indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    total_photos: Mapped[int] = mapped_column(Integer, default=0)
    indexed_photos: Mapped[int] = mapped_column(Integer, default=0)
    photos: Mapped[list["IndexedPhoto"]] = relationship("IndexedPhoto", back_populates="drive", cascade="all, delete-orphan")
