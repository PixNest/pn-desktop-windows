"""Thumbnail generation and caching service."""
from __future__ import annotations
import asyncio
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

THUMB_SIZE = (256, 256)
SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff", ".webp", ".heic", ".heif"}


class ThumbnailService:
    def __init__(self, cache_dir: Path) -> None:
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def get_cache_path(self, photo_id: str) -> Path:
        # Shard by first 2 chars to avoid huge directories
        shard = photo_id[:2]
        return self.cache_dir / shard / f"{photo_id}.jpg"

    def thumbnail_exists(self, photo_id: str) -> bool:
        return self.get_cache_path(photo_id).exists()

    def generate_sync(self, source_path: str, photo_id: str) -> Optional[str]:
        """Generate thumbnail synchronously. Returns thumbnail path or None on failure."""
        try:
            from PIL import Image, ExifTags
            source = Path(source_path)
            if not source.exists():
                return None
            if source.suffix.lower() not in SUPPORTED_EXTENSIONS:
                return None
            output_path = self.get_cache_path(photo_id)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with Image.open(source) as img:
                # Fix EXIF orientation
                try:
                    exif = img._getexif()
                    if exif:
                        orientation_key = next((k for k, v in ExifTags.TAGS.items() if v == "Orientation"), None)
                        if orientation_key and orientation_key in exif:
                            orientation = exif[orientation_key]
                            if orientation == 3:
                                img = img.rotate(180, expand=True)
                            elif orientation == 6:
                                img = img.rotate(270, expand=True)
                            elif orientation == 8:
                                img = img.rotate(90, expand=True)
                except Exception:
                    pass
                img.thumbnail(THUMB_SIZE, Image.LANCZOS)
                img = img.convert("RGB")
                img.save(output_path, "JPEG", quality=85, optimize=True)
            return str(output_path)
        except Exception as e:
            logger.warning("Thumbnail generation failed for %s: %s", source_path, e)
            return None

    async def generate(self, source_path: str, photo_id: str) -> Optional[str]:
        """Async wrapper - runs sync generation in thread pool."""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self.generate_sync, source_path, photo_id)
