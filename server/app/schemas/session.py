from datetime import datetime
from typing import Optional

from pydantic import Field

from app.models.session import SessionStatus
from app.schemas.base import APIModel


class BackupSessionInfo(APIModel):
    device_name: Optional[str] = None
    device_model: Optional[str] = None
    network_type: Optional[str] = None
    is_charging: bool = False
    battery_level: int = Field(default=0, ge=0, le=100)
    app_version: Optional[str] = None
    os_version: Optional[str] = None
    additional_info: dict[str, str] = Field(default_factory=dict)


class StartSessionRequest(APIModel):
    device_id: str
    session_info: BackupSessionInfo


class BackupSessionUpdateRequest(APIModel):
    processed_items: Optional[int] = None
    successful_backups: Optional[int] = None
    failed_backups: Optional[int] = None
    skipped_items: Optional[int] = None
    total_size: Optional[int] = None
    status: Optional[SessionStatus] = None
    error_message: Optional[str] = None


class BackupSessionResponse(APIModel):
    id: str
    user_id: str
    device_id: str
    start_time: datetime
    end_time: Optional[datetime]
    status: SessionStatus
    total_items: int
    processed_items: int
    successful_backups: int
    failed_backups: int
    skipped_items: int
    total_size: int
    error_message: Optional[str]
    errors: list[str]
    session_info: dict
