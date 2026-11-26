"""Async background task queue for thumbnail generation, face detection, and drive indexing."""
from __future__ import annotations
import asyncio
import logging
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Coroutine, Optional

logger = logging.getLogger(__name__)


class TaskType(str, Enum):
    thumbnail = "thumbnail"
    face_detect = "face_detect"
    drive_index = "drive_index"


@dataclass
class WorkerTask:
    task_type: TaskType
    payload: dict[str, Any]
    priority: int = 5  # Lower = higher priority


@dataclass
class WorkerStatus:
    total_queued: int = 0
    total_processed: int = 0
    currently_processing: int = 0
    current_task_type: Optional[str] = None
    is_running: bool = False
    errors: int = 0


class BackgroundWorker:
    def __init__(self) -> None:
        self._queue: asyncio.Queue[WorkerTask] = asyncio.Queue()
        self._status = WorkerStatus()
        self._task: asyncio.Task | None = None
        self._handlers: dict[TaskType, Callable] = {}
        self._running = False

    def register_handler(self, task_type: TaskType, handler: Callable) -> None:
        self._handlers[task_type] = handler

    def get_status(self) -> WorkerStatus:
        return WorkerStatus(
            total_queued=self._queue.qsize(),
            total_processed=self._status.total_processed,
            currently_processing=self._status.currently_processing,
            current_task_type=self._status.current_task_type,
            is_running=self._running,
            errors=self._status.errors,
        )

    async def enqueue(self, task_type: TaskType, payload: dict[str, Any], priority: int = 5) -> None:
        task = WorkerTask(task_type=task_type, payload=payload, priority=priority)
        await self._queue.put(task)
        self._status.total_queued += 1

    def enqueue_sync(self, task_type: TaskType, payload: dict[str, Any], loop: asyncio.AbstractEventLoop, priority: int = 5) -> None:
        """Thread-safe enqueue from synchronous code (e.g., watchdog thread)."""
        task = WorkerTask(task_type=task_type, payload=payload, priority=priority)
        asyncio.run_coroutine_threadsafe(self._queue.put(task), loop)
        self._status.total_queued += 1

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._run())
        logger.info("BackgroundWorker started")

    async def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        logger.info("BackgroundWorker stopped")

    async def _run(self) -> None:
        while self._running:
            try:
                task = await asyncio.wait_for(self._queue.get(), timeout=1.0)
                self._status.currently_processing = 1
                self._status.current_task_type = task.task_type.value
                handler = self._handlers.get(task.task_type)
                if handler:
                    try:
                        await handler(task.payload)
                        self._status.total_processed += 1
                    except Exception as e:
                        logger.warning("Task %s failed: %s", task.task_type, e)
                        self._status.errors += 1
                self._queue.task_done()
                self._status.currently_processing = 0
                self._status.current_task_type = None
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("Worker loop error: %s", e)


_worker_instance: Optional["BackgroundWorker"] = None


def _set_worker(w: "BackgroundWorker") -> None:
    global _worker_instance
    _worker_instance = w


def get_worker() -> Optional["BackgroundWorker"]:
    return _worker_instance
