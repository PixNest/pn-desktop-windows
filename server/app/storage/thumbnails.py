import io
import logging
import subprocess
from pathlib import Path
from typing import Optional

from PIL import Image

logger = logging.getLogger(__name__)


def generate_thumbnail(
    source: Path | bytes,
    destination: Path,
    max_size: int = 300,
    encryptor: Optional[object] = None,
) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)

    # Check if it's a video by extension if source is a Path
    is_video = False
    if isinstance(source, Path):
        ext = source.suffix.lower()
        if ext in {".mp4", ".mov", ".m4v", ".avi"}:
            is_video = True

    thumb_bytes = None

    if is_video and isinstance(source, Path):
        try:
            # Use ffmpeg to extract a frame from the video
            # We take the frame at 1 second mark
            cmd = [
                "ffmpeg",
                "-ss", "00:00:01",
                "-i", str(source),
                "-vframes", "1",
                "-q:v", "2",
                "-f", "image2pipe",
                "-vcodec", "mjpeg",
                "pipe:1"
            ]
            process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            out, err = process.communicate(timeout=10)
            if process.returncode == 0:
                img_data = io.BytesIO(out)
                with Image.open(img_data) as img:
                    img.thumbnail((max_size, max_size))
                    out_io = io.BytesIO()
                    img.convert("RGB").save(out_io, format="JPEG", quality=85)
                    thumb_bytes = out_io.getvalue()
            else:
                logger.error("FFmpeg failed to extract frame: %s", err.decode())
        except Exception as e:
            logger.error("Error generating video thumbnail with FFmpeg: %s", e)

    if thumb_bytes is None:
        # Fallback to PIL for images or if FFmpeg failed
        try:
            if isinstance(source, bytes):
                img_data = io.BytesIO(source)
            else:
                img_data = source

            with Image.open(img_data) as img:
                img.thumbnail((max_size, max_size))
                out_io = io.BytesIO()
                img.convert("RGB").save(out_io, format="JPEG", quality=85)
                thumb_bytes = out_io.getvalue()
        except Exception as e:
            logger.error("Error generating image thumbnail: %s", e)
            return

    if encryptor and hasattr(encryptor, "encrypt_bytes"):
        thumb_bytes = encryptor.encrypt_bytes(thumb_bytes)

    with open(destination, "wb") as f:
        f.write(thumb_bytes)
