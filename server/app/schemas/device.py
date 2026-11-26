from datetime import datetime, time
from typing import List, Optional

from pydantic import Field

from app.models.device import DeviceRole
from app.schemas.base import APIModel


class DeviceSettings(APIModel):
    auto_backup_enabled: bool = True
    backup_only_on_wifi: bool = True
    backup_only_when_charging: bool = False
    allowed_extensions: List[str] = Field(
        default_factory=lambda: [
            ".jpg",
            ".jpeg",
            ".png",
            ".gif",
            ".heic",
            ".mp4",
            ".mov",
        ]
    )
    max_file_size: int = 100 * 1024 * 1024
    compress_images: bool = False
    image_quality: int = Field(default=85, ge=0, le=100)
    backup_start_time: time = time(22, 0)
    backup_end_time: time = time(6, 0)


class BackupStats(APIModel):
    total_photos: int = 0
    total_videos: int = 0
    total_size: int = 0
    failed_backups: int = 0
    successful_backups: int = 0
    last_backup_date: Optional[datetime] = None


class DeviceRegistrationRequest(APIModel):
    device_name: str
    device_model: str
    device_identifier: Optional[str] = None
    nickname: Optional[str] = None
    settings: Optional[DeviceSettings] = None


class DeviceResponse(APIModel):
    id: str
    user_id: str
    device_name: str
    device_model: str
    device_identifier: Optional[str]
    nickname: Optional[str]
    api_key: Optional[str]
    role: DeviceRole = DeviceRole.client
    host_address: Optional[str]
    registered_date: datetime
    last_seen: datetime
    is_active: bool
    is_trusted: bool
    is_deleted: bool
    deleted_at: Optional[datetime]
    settings: DeviceSettings
    stats: BackupStats


class DeviceUpdateRequest(APIModel):
    settings: DeviceSettings


class DeviceMetadataUpdateRequest(APIModel):
    nickname: Optional[str] = Field(default=None, max_length=100)
    is_trusted: Optional[bool] = None
