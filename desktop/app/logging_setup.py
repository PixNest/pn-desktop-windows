import logging
import sys
from pathlib import Path

from .config import LOG_PATH, ensure_app_dirs


def setup_logging(log_path: Path | None = None) -> None:
    ensure_app_dirs()
    target = log_path or LOG_PATH
    handlers = [
        logging.FileHandler(target, encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ]
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=handlers,
    )
