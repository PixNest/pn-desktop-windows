from datetime import datetime
from typing import Optional

from pydantic import Field

from app.models.media import BackupStatus, MediaType
from app.schemas.base import APIModel


class MediaMetadata(APIModel):
    width: Optional[int] = None
    height: Optional[int] = None
    camera_make: Optional[str] = None
    camera_model: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    location: Optional[str] = None
    duration: Optional[float] = None
    file_hash: Optional[str] = None
    captured_at: Optional[datetime] = None
    category: Optional[str] = Field(default=None, max_length=50)
    additional_data: dict[str, str] = Field(default_factory=dict)


class FolderInfo(APIModel):
    folder_name: str
    media_count: int
    latest_date: Optional[datetime] = None
    cover_media_id: Optional[str] = None


class FolderListResponse(APIModel):
    folders: list[FolderInfo]


class MediaResponse(APIModel):
    id: str
    user_id: str
    device_id: str
    session_id: Optional[str]
    file_name: str
    server_path: str
    file_extension: str
    file_size: int
    content_hash: str
    created_date: datetime
    original_date: Optional[datetime]
    last_modified_date: Optional[datetime]
    media_type: MediaType
    description: Optional[str]
    metadata: MediaMetadata
    status: BackupStatus
    error_message: Optional[str]
    thumbnail_path: Optional[str]
    is_favorite: bool
    is_encrypted: bool
    tags: list[str]
    folder_name: Optional[str] = None


class MediaSearchResponse(APIModel):
    total: int
    items: list[MediaResponse]


class MediaFavoriteRequest(APIModel):
    is_favorite: bool


class MediaTagUpdateRequest(APIModel):
    tags: list[str] = Field(default_factory=list)


class AlbumCreateRequest(APIModel):
    name: str = Field(min_length=1, max_length=150)
    description: Optional[str] = Field(default=None, max_length=500)
    cover_media_id: Optional[str] = None


class AlbumResponse(APIModel):
    id: str
    user_id: str
    name: str
    description: Optional[str]
    cover_media_id: Optional[str]
    is_archived: bool
    created_at: datetime
    updated_at: datetime
    media_ids: list[str] = Field(default_factory=list)


class AlbumAddItemsRequest(APIModel):
    media_ids: list[str] = Field(default_factory=list)


class MediaSearchFilters(APIModel):
    query: Optional[str] = None
    from_date: Optional[datetime] = None
    to_date: Optional[datetime] = None
    favorites_only: bool = False
    tags: list[str] = Field(default_factory=list)
    camera_make: Optional[str] = None
    location: Optional[str] = None
    media_type: Optional[MediaType] = None
    folder_name: Optional[str] = None


class ResumableUploadStartRequest(APIModel):
    session_id: str
    file_name: str
    total_size: int
    chunk_size: int = Field(default=5 * 1024 * 1024, ge=64 * 1024, le=64 * 1024 * 1024)
    metadata: Optional[MediaMetadata] = None


class ResumableUploadStartResponse(APIModel):
    upload_id: str
    chunk_size: int


class ResumableChunkResponse(APIModel):
    upload_id: str
    uploaded_bytes: int
    total_size: int
    status: str


class RetryHintsResponse(APIModel):
    initial_interval_seconds: int
    max_interval_seconds: int
    jitter_factor: float


class MediaHashItem(APIModel):
    media_id: str
    content_hash: str
    file_size: int
    created_date: datetime
    original_date: Optional[datetime]


class MediaHashListResponse(APIModel):
    total: int
    items: list[MediaHashItem]
    next_cursor: Optional[str]
