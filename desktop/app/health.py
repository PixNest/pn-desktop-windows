from __future__ import annotations

import socket
import threading
import time
import urllib.error
import urllib.request
from typing import Callable


class HealthPoller:
    def __init__(self, port_getter: Callable[[], int], on_status: Callable[[str], None], interval: float = 3.0) -> None:
        self.port_getter = port_getter
        self.on_status = on_status
        self.interval = interval
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_status = "unknown"

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=2)

    def _run(self) -> None:
        while not self._stop_event.is_set():
            status = self._check()
            if status != self._last_status:
                self._last_status = status
                self.on_status(status)
            time.sleep(self.interval)

    def _check(self) -> str:
        port = self.port_getter()
        url = f"http://127.0.0.1:{port}/api/health"
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "PixNest-Desktop",
                "X-Pixnest-Internal": "desktop",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=2) as resp:
                if resp.status == 200:
                    return "running"
        except (urllib.error.URLError, ConnectionError, TimeoutError, socket.timeout, OSError):
            return "stopped"
        return "stopped"
