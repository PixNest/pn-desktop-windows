from functools import lru_cache
import os
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "PhotoVideoBackupAPI"
    environment: Literal["development", "production", "test"] = "development"
    api_prefix: str = "/api"

    database_url: str = "sqlite+aiosqlite:///./photo_backup.db"

    jwt_secret_key: str = "change-me-to-a-long-random-string"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expires_minutes: int = 240
    jwt_refresh_token_expires_days: int = 30

    storage_base_path: Path = Path.home() / "MediaBackup"
    thumbnails_subdir: str = "Thumbnails"

    max_upload_bytes: int = 250 * 1024 * 1024

    host_identifier: str = "pixnest-host"
    host_name: str = "PixNest Home Server"
    host_description: str = "Self-hosted PixNest media hub"

    # Encryption
    encryption_master_secret: str | None = None
    encryption_salt: str = "pixnest-default-salt-change-me"

    # Intelligence / Face Recognition
    intelligence_enabled: bool = True
    face_confidence_auto_assign: float = 0.95  # ≥ this → auto assign
    face_confidence_prompt: float = 0.70        # ≥ this → prompt user
    thumbnails_cache_dir: Path = Path(os.environ.get("THUMBNAILS_CACHE_DIR", Path.home() / ".local" / "share" / "PixNest" / "thumbnails"))

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
