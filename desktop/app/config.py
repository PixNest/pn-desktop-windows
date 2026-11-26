from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict

APP_NAME = "PixNest"


def _app_support_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    if os.name == "nt":
        return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / APP_NAME
    data_home = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return data_home / APP_NAME


APP_SUPPORT_DIR = _app_support_dir()
CONFIG_PATH = APP_SUPPORT_DIR / "config.json"
LOG_PATH = APP_SUPPORT_DIR / "app.log"
DEFAULT_CONFIG: Dict[str, Any] = {
    "database_path": str(APP_SUPPORT_DIR / "pn-server.db"),
    "storage_path": str(APP_SUPPORT_DIR / "storage"),
    "port": 8000,
    "auto_start": True,
    "theme": "dark",
}


def ensure_app_dirs() -> None:
    APP_SUPPORT_DIR.mkdir(parents=True, exist_ok=True)
    (APP_SUPPORT_DIR / "storage").mkdir(parents=True, exist_ok=True)
    (APP_SUPPORT_DIR / "thumbnails").mkdir(parents=True, exist_ok=True)


def load_config() -> Dict[str, Any]:
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            return {
                "database_path": str(data.get("database_path", DEFAULT_CONFIG["database_path"])),
                "storage_path": str(data.get("storage_path", DEFAULT_CONFIG["storage_path"])),
                "port": int(data.get("port", DEFAULT_CONFIG["port"])),
                "auto_start": bool(data.get("auto_start", DEFAULT_CONFIG["auto_start"])),
                "theme": str(data.get("theme", DEFAULT_CONFIG["theme"])),
            }
        except (json.JSONDecodeError, OSError, ValueError):
            return DEFAULT_CONFIG.copy()
    return DEFAULT_CONFIG.copy()


def save_config(config: Dict[str, Any]) -> None:
    ensure_app_dirs()
    CONFIG_PATH.write_text(json.dumps(config, indent=2), encoding="utf-8")
