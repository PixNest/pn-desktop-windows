#!/usr/bin/env python3
from __future__ import annotations

import logging
import os
from pathlib import Path

import uvicorn


def _prepare_paths() -> None:
    storage_base = os.environ.get("STORAGE_BASE_PATH")
    if storage_base:
        Path(storage_base).mkdir(parents=True, exist_ok=True)


def main() -> None:
    log_path = os.environ.get("PIXNEST_LOG_PATH")
    handlers = [logging.StreamHandler()]
    if log_path:
        log_file = Path(log_path)
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", handlers=handlers)

    port = int(os.environ.get("PORT") or os.environ.get("PIXNEST_PORT") or 8000)
    # Bind to all interfaces by default so remote clients can reach the server.
    host = os.environ.get("HOST") or os.environ.get("PIXNEST_HOST") or "0.0.0.0"

    # Ensure storage path exists if provided by the desktop wrapper
    _prepare_paths()

    logging.info("Starting PixNest backend via uvicorn on %s:%s", host, port)
    # uvicorn will read env-driven settings from app.core.config (pydantic Settings)
    uvicorn.run("app.main:app", host=host, port=port, reload=False, log_level="info")


if __name__ == "__main__":
    main()
