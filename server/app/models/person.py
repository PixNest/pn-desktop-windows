from __future__ import annotations
from datetime import datetime
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base
from app.utils.id import new_id
from app.utils.time import utc_now


class Person(Base):
    __tablename__ = "people"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str | None] = mapped_column(String(255))
    embedding_json: Mapped[str | None] = mapped_column(Text)  # JSON float array (average of confirmed)
    photo_count: Mapped[int] = mapped_column(Integer, default=0)
    confirmed_count: Mapped[int] = mapped_column(Integer, default=0)
    is_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    thumbnail_path: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)
    face_detections: Mapped[list["FaceDetection"]] = relationship("FaceDetection", back_populates="person")


class FaceDetection(Base):
    __tablename__ = "face_detections"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    indexed_photo_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("indexed_photos.id"))
    media_item_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("media_items.id"))
    person_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("people.id"))
    embedding_json: Mapped[str] = mapped_column(Text, nullable=False)  # JSON float array
    confidence: Mapped[float] = mapped_column(default=0.0)
    user_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    bbox_json: Mapped[str | None] = mapped_column(Text)  # JSON [top, right, bottom, left]
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    person: Mapped["Person | None"] = relationship("Person", back_populates="face_detections")
    indexed_photo: Mapped["IndexedPhoto | None"] = relationship(
        "IndexedPhoto",
        back_populates="face_detections",
        foreign_keys=[indexed_photo_id],
    )
