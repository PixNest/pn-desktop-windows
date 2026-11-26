"""Watchdog-based folder monitor for external drives and local directories."""
from __future__ import annotations
import asyncio
import logging
import threading
from pathlib import Path
from typing import Callable, Optional

logger = logging.getLogger(__name__)

try:
    from watchdog.observers import Observer
    from watchdog.events import FileSystemEventHandler, FileCreatedEvent
    WATCHDOG_AVAILABLE = True
except ImportError:
    WATCHDOG_AVAILABLE = False
    logger.info("watchdog not available — drive watching disabled")


PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff", ".webp", ".heic", ".heif", ".raw", ".cr2", ".nef"}


class _PhotoHandler:
    """Minimal Watchdog handler — only handles file creation events."""
    def __init__(self, on_new_file: Callable[[str], None]) -> None:
        self.on_new_file = on_new_file

    def dispatch(self, event) -> None:
        if not event.is_directory and hasattr(event, 'src_path'):
            path = Path(event.src_path)
            if path.suffix.lower() in PHOTO_EXTENSIONS:
                # Check it's a creation event
                if event.event_type == 'created':
                    try:
                        self.on_new_file(str(path))
                    except Exception as e:
                        logger.warning("Error handling new file %s: %s", path, e)

    # Required watchdog handler methods
    def on_created(self, event): self.dispatch(event)
    def on_modified(self, event): pass
    def on_deleted(self, event): pass
    def on_moved(self, event): pass


class DriveWatcher:
    def __init__(self, on_new_file: Callable[[str, str], None]) -> None:
        """on_new_file(drive_id, file_path)"""
        self._on_new_file = on_new_file
        self._observer: Optional[object] = None
        self._watches: dict[str, tuple[str, object]] = {}  # drive_id -> (path, watch_handle)
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._running = False

    def start(self) -> None:
        if not WATCHDOG_AVAILABLE:
            return
        if self._running:
            return
        self._running = True
        self._observer = Observer()
        self._thread = threading.Thread(target=self._run_observer, daemon=True)
        self._thread.start()
        logger.info("DriveWatcher started")

    def stop(self) -> None:
        self._running = False
        if self._observer:
            try:
                self._observer.stop()
                if self._thread:
                    self._thread.join(timeout=5)
            except Exception:
                pass
        logger.info("DriveWatcher stopped")

    def _run_observer(self) -> None:
        try:
            self._observer.start()
            while self._running:
                import time
                time.sleep(1)
            self._observer.stop()
            self._observer.join()
        except Exception as e:
            logger.error("DriveWatcher observer error: %s", e)

    def watch_drive(self, drive_id: str, path: str) -> None:
        if not WATCHDOG_AVAILABLE or not self._observer:
            return
        with self._lock:
            if drive_id in self._watches:
                return
            drive_path = Path(path)
            if not drive_path.exists():
                logger.info("Drive path %s does not exist, skipping watch", path)
                return
            handler = _PhotoHandler(lambda fp: self._on_new_file(drive_id, fp))
            watch = self._observer.schedule(handler, str(drive_path), recursive=True)
            self._watches[drive_id] = (path, watch)
            logger.info("Watching drive %s at %s", drive_id, path)

    def unwatch_drive(self, drive_id: str) -> None:
        if not WATCHDOG_AVAILABLE or not self._observer:
            return
        with self._lock:
            entry = self._watches.pop(drive_id, None)
            if entry:
                _, watch = entry
                try:
                    self._observer.unschedule(watch)
                except Exception:
                    pass

    def check_drive_status(self, path: str) -> bool:
        """Returns True if the path is currently accessible."""
        return Path(path).exists()
