from __future__ import annotations
from datetime import datetime
from enum import Enum
from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy import Enum as SqlEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base
from app.utils.id import new_id
from app.utils.time import utc_now


class PhotoIndexStatus(str, Enum):
    pending = "pending"
    thumbnailed = "thumbnailed"
    face_detected = "face_detected"
    completed = "completed"
    failed = "failed"


class IndexedPhoto(Base):
    __tablename__ = "indexed_photos"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    drive_id: Mapped[str] = mapped_column(String(36), ForeignKey("indexed_drives.id"), nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_hash: Mapped[str | None] = mapped_column(String(64))
    file_size: Mapped[int] = mapped_column(Integer, default=0)
    thumbnail_path: Mapped[str | None] = mapped_column(String(500))
    exif_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    index_status: Mapped[PhotoIndexStatus] = mapped_column(SqlEnum(PhotoIndexStatus), default=PhotoIndexStatus.pending)
    error_message: Mapped[str | None] = mapped_column(String(500))
    indexed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    drive: Mapped["IndexedDrive"] = relationship("IndexedDrive", back_populates="photos")
    face_detections: Mapped[list["FaceDetection"]] = relationship(
        "FaceDetection",
        back_populates="indexed_photo",
        cascade="all, delete-orphan",
        foreign_keys="[FaceDetection.indexed_photo_id]",
    )
