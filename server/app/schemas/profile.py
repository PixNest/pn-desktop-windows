from __future__ import annotations

from typing import Optional

from pydantic import EmailStr, Field

from app.schemas.base import APIModel


class VisibilityFilters(APIModel):
    include_photos: bool = True
    include_videos: bool = True
    location_whitelist: list[str] = Field(default_factory=list)
    tag_whitelist: list[str] = Field(default_factory=list)


class BackupPreferences(APIModel):
    auto_backup_enabled: bool = True
    wifi_only: bool = True
    charging_only: bool = False


class UserPreferences(APIModel):
    backup: BackupPreferences = Field(default_factory=BackupPreferences)
    visibility: VisibilityFilters = Field(default_factory=VisibilityFilters)


class UserProfileResponse(APIModel):
    user_id: str
    username: str
    email: EmailStr
    display_name: Optional[str]
    preferences: UserPreferences


class UserProfileUpdateRequest(APIModel):
    email: Optional[EmailStr] = None
    display_name: Optional[str] = Field(default=None, max_length=100)


class UserPreferencesUpdateRequest(APIModel):
    preferences: UserPreferences


class PasswordChangeRequest(APIModel):
    current_password: str = Field(min_length=8, max_length=100)
    new_password: str = Field(min_length=8, max_length=100)
