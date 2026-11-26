from datetime import datetime

from app.schemas.base import APIModel
from app.schemas.device import BackupStats as DeviceBackupStats


class DeviceStatsResponse(DeviceBackupStats):
    pass


class SystemStatsResponse(APIModel):
    total_devices: int
    active_devices: int
    total_media_items: int
    total_photos: int
    total_videos: int
    total_storage_used: int
    available_storage: int
    last_backup_activity: datetime | None
