from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from app.core.config import get_settings
from app.utils.id import new_id


class StorageManager:
    def __init__(self, base_path: Path | None = None) -> None:
        settings = get_settings()
        self.base_path = base_path or settings.storage_base_path
        self.thumbnails_dir = self.base_path / settings.thumbnails_subdir
        self.base_path.mkdir(parents=True, exist_ok=True)
        self.thumbnails_dir.mkdir(parents=True, exist_ok=True)

    def user_path(self, user_id: str, username: str | None = None) -> Path:
        path = self.base_path / self._user_directory_name(user_id, username)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def device_path(self, user_id: str, username: str | None, device_id: str) -> Path:
        path = self.user_path(user_id, username) / "devices" / device_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def media_file_path(
        self,
        user_id: str,
        username: str | None,
        timestamp: datetime,
        filename: str,
    ) -> Path:
        base = self.user_path(user_id, username)
        dated_dir = (
            base
            / f"{timestamp.year:04d}"
            / f"{timestamp.month:02d}"
            / f"{timestamp.day:02d}"
        )
        dated_dir.mkdir(parents=True, exist_ok=True)
        return dated_dir / filename

    def unique_media_file_path(
        self,
        user_id: str,
        username: str | None,
        timestamp: datetime,
        original_name: str | None,
        extension: str,
    ) -> tuple[Path, str]:
        """Return (full_path, stored_filename), preserving the original name.

        Falls back to a UUID stem when the name is empty, and appends a short
        random suffix on the rare collision where the same filename already
        exists in the same dated directory.
        """
        stem = ""
        if original_name:
            raw_stem = Path(original_name).stem
            stem = re.sub(r"[^\w\s.\-]", "_", raw_stem).strip()
            stem = re.sub(r"\s+", "_", stem)[:128]
        if not stem:
            stem = new_id()
        base = self.user_path(user_id, username)
        dated_dir = (
            base
            / f"{timestamp.year:04d}"
            / f"{timestamp.month:02d}"
            / f"{timestamp.day:02d}"
        )
        dated_dir.mkdir(parents=True, exist_ok=True)
        candidate = f"{stem}{extension}"
        if (dated_dir / candidate).exists():
            candidate = f"{stem}_{new_id()[:8]}{extension}"
        return dated_dir / candidate, candidate

    def thumbnail_path(self, media_id: str) -> Path:
        return self.thumbnails_dir / f"{media_id}.jpg"

    @staticmethod
    def _user_directory_name(user_id: str, username: str | None) -> str:
        if username:
            slug = re.sub(r"[^a-z0-9]+", "-", username.strip().lower()).strip("-")
        else:
            slug = ""
        if slug:
            return f"{slug}-{user_id}"
        return user_id

    def temp_upload_path(self, upload_id: str) -> Path:
        path = self.base_path / "_tmp" / upload_id
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def preview_path(self, media_id: str, max_width: int) -> Path:
        previews_dir = self.base_path / "_previews"
        previews_dir.mkdir(parents=True, exist_ok=True)
        return previews_dir / f"{media_id}_{max_width}.jpg"
