from __future__ import annotations
from datetime import datetime
from typing import Optional
from pydantic import BaseModel


class DriveCreate(BaseModel):
    label: str
    path: str


class DriveResponse(BaseModel):
    id: str
    label: str
    path: str
    status: str
    added_at: datetime
    last_indexed_at: Optional[datetime] = None
    total_photos: int
    indexed_photos: int
    is_connected: bool

    model_config = {"from_attributes": True}


class PersonResponse(BaseModel):
    id: str
    name: Optional[str] = None
    photo_count: int
    confirmed_count: int
    is_confirmed: bool
    thumbnail_path: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class PersonUpdate(BaseModel):
    name: str


class MergePeopleRequest(BaseModel):
    source_id: str   # will be merged INTO target
    target_id: str


class RetrainRequest(BaseModel):
    confirmed_detection_ids: list[str]


class FaceDetectionResponse(BaseModel):
    id: str
    person_id: Optional[str] = None
    confidence: float
    user_confirmed: bool
    bbox_json: Optional[str] = None
    detected_at: datetime
    photo_id: Optional[str] = None   # indexed_photo_id or media_item_id

    model_config = {"from_attributes": True}


class WorkerStatusResponse(BaseModel):
    total_queued: int
    total_processed: int
    currently_processing: int
    current_task_type: Optional[str] = None
    is_running: bool
    errors: int
    face_recognition_available: bool


class TimelinePhotoItem(BaseModel):
    id: str
    file_name: str
    thumbnail_url: str
    date: Optional[datetime] = None
    source: str  # "upload" or drive_id
    is_drive_connected: bool = True


class TimelineGroup(BaseModel):
    year: int
    month: int
    label: str  # "May 2025"
    count: int
    photos: list[TimelinePhotoItem]


class TimelineResponse(BaseModel):
    groups: list[TimelineGroup]
    total: int


class SearchRequest(BaseModel):
    person_id: Optional[str] = None
    person_name: Optional[str] = None
    from_date: Optional[datetime] = None
    to_date: Optional[datetime] = None
    drive_id: Optional[str] = None
    query: Optional[str] = None
    page: int = 1
    page_size: int = 50


class SearchResponse(BaseModel):
    items: list[TimelinePhotoItem]
    total: int
    page: int
    page_size: int


class AlbumItem(BaseModel):
    drive_id: Optional[str] = None
    drive_label: Optional[str] = None
    folder_path: str
    folder_name: str
    photo_count: int
    thumbnail_url: Optional[str] = None
    is_connected: bool = True


class AlbumsResponse(BaseModel):
    albums: list[AlbumItem]
