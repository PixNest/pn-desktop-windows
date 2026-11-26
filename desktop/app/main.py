from __future__ import annotations

import base64
import json
import logging
import os
import re
import socket
import sqlite3
import subprocess
import sys
import time
import webbrowser
import urllib.request
from pathlib import Path
from typing import Any, Dict

if not __package__:  # When running as a script, ensure package imports resolve
  here = Path(__file__).resolve().parent
  sys.path.insert(0, str(here))
  sys.path.insert(0, str(here.parent))
  __package__ = "app"

try:
  import webview
except ImportError:  # pywebview may be unavailable in headless CI
  webview = None

from app.config import APP_SUPPORT_DIR, LOG_PATH, APP_NAME, ensure_app_dirs, load_config, save_config
from app.health import HealthPoller
from app.logging_setup import setup_logging
from app.runner import BackendRunner


def _resolve_server_dir() -> Path:
  override = os.environ.get("PIXNEST_SERVER_DIR")
  if override:
    candidate = Path(override).expanduser()
    if candidate.exists():
      return candidate
  if hasattr(sys, "_MEIPASS"):
    candidate = Path(sys._MEIPASS) / "server"
    if candidate.exists():
      return candidate
  return Path(__file__).resolve().parents[2] / "server"


SERVER_DIR = _resolve_server_dir()
if not SERVER_DIR.exists():
  logging.getLogger(__name__).warning("Backend server directory not found at %s", SERVER_DIR)


def _resolve_asset(name: str) -> Path | None:
  candidates = []
  if hasattr(sys, "_MEIPASS"):
    candidates.append(Path(sys._MEIPASS) / name)
    candidates.append(Path(sys._MEIPASS) / "desktop" / "icons" / name)
  here = Path(__file__).resolve()
  app_root = here.parents[2]
  candidates.append(here.parents[1] / "icons" / name)
  candidates.append(app_root / "desktop" / "icons" / name)
  candidates.append(app_root / name)
  for candidate in candidates:
    if candidate.exists():
      return candidate
  return None


def _logo_data_uri(name: str) -> str:
  logo_path = _resolve_asset(name)
  if not logo_path:
    return ""
  try:
    data = logo_path.read_bytes()
    encoded = base64.b64encode(data).decode("ascii")
    return f"data:image/png;base64,{encoded}"
  except Exception:
    return ""


# Dark palette prefers light-on-dark artwork; light palette prefers colored-on-light artwork.
# Prefer square logos per palette: blue for dark, white for light (filename typo kept for shipped asset).
LOGO_FULL_DARK = _logo_data_uri("logo_only_round_blue.png") or _logo_data_uri("logo_only_square_blue.png") or _logo_data_uri("logo_final_with_text_white.png") or _logo_data_uri("Logo.png")
LOGO_FULL_LIGHT = _logo_data_uri("logo_only_round_white.png") or _logo_data_uri("logo_only_square_white.png") or _logo_data_uri("logo_only_quare_white.png") or _logo_data_uri("logo_final_with_text_blue.png") or LOGO_FULL_DARK
LOGO_LOGIN = _logo_data_uri("logo_final_with_text_blue.png") or LOGO_FULL_LIGHT
LOGO_ICON_DARK = LOGO_FULL_DARK
LOGO_ICON_LIGHT = LOGO_FULL_LIGHT


def get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # Connect to a public DNS server (doesn't actually send data)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


class AppAPI:
  def __init__(self, runner: BackendRunner, config: Dict[str, Any], set_config_cb, get_status_cb) -> None:
    self.runner = runner
    self.config = config
    self.set_config_cb = set_config_cb
    self.get_status_cb = get_status_cb
    # Default to all interfaces so the advertised client URL is reachable remotely.
    self.host = os.environ.get("PIXNEST_HOST", "0.0.0.0")
    self.storage_path = str(Path(self.config.get("storage_path", APP_SUPPORT_DIR / "storage")).expanduser())
    self._migrate_db()

  def _migrate_db(self):
    db_path = self.config.get("database_path")
    if not db_path or not Path(db_path).exists():
        return
    
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        # Check if is_encrypted column exists in media_items
        cursor.execute("PRAGMA table_info(media_items)")
        columns = [row[1] for row in cursor.fetchall()]
        
        if "is_encrypted" not in columns:
            logging.info("Migrating database: adding is_encrypted column to media_items")
            cursor.execute("ALTER TABLE media_items ADD COLUMN is_encrypted BOOLEAN DEFAULT 0")
            conn.commit()
            
        conn.close()
    except Exception as e:
        logging.error(f"Error migrating database: {e}")

  def get_state(self) -> Dict[str, Any]:
    host_display = self.host
    if self.host == "0.0.0.0":
        host_display = get_local_ip()

    return {
      "config": self.config,
      "status": self.get_status_cb(),
      "running": self.runner.is_running(),
      "log_path": str(LOG_PATH),
      "host": self.host,
      "client_url": f"http://{host_display}:{self.config['port']}",
      "storage_path": self.storage_path,
      "auto_start": bool(self.config.get("auto_start", True)),
      "theme": self.config.get("theme", "dark"),
    }

  def save_and_restart(self, payload: Dict[str, Any]) -> Dict[str, Any]:
    merged = {**self.config, **payload}
    normalized = self._normalize(merged)
    self.config = normalized
    self.storage_path = str(Path(normalized["storage_path"]).expanduser())
    self.set_config_cb(normalized)
    self.runner.restart(normalized)
    return {"ok": True, "status": self.get_status_cb()}

  def save_config_only(self, payload: Dict[str, Any]) -> Dict[str, Any]:
    merged = {**self.config, **payload}
    normalized = self._normalize(merged)
    self.config = normalized
    self.storage_path = str(Path(normalized["storage_path"]).expanduser())
    self.set_config_cb(normalized)
    return {"ok": True, "status": self.get_status_cb()}

  def start_stop(self) -> Dict[str, Any]:
    if self.runner.is_running():
      self.runner.stop()
    else:
      self.runner.start(self.config)
    return {"ok": True, "status": self.get_status_cb()}

  def open_ui(self) -> Dict[str, Any]:
    url = f"http://{self.host}:{self.config['port']}/docs"
    webbrowser.open(url)
    return {"ok": True, "url": url}

  def open_web_app(self) -> Dict[str, Any]:
    url = f"http://{self.host}:{self.config['port']}/"
    webbrowser.open(url)
    return {"ok": True, "url": url}

  def open_storage(self) -> Dict[str, Any]:
    try:
      if os.name == "nt":
        os.startfile(self.storage_path)
      else:
        opener = "open" if sys.platform == "darwin" else "xdg-open"
        subprocess.Popen([opener, self.storage_path])
      return {"ok": True}
    except (OSError, AttributeError):
      return {"ok": False, "path": self.storage_path}

  def view_logs(self) -> Dict[str, Any]:
    try:
      if os.name == "nt":
        os.startfile(str(LOG_PATH))
      else:
        opener = "open" if sys.platform == "darwin" else "xdg-open"
        subprocess.Popen([opener, str(LOG_PATH)])
      return {"ok": True, "path": str(LOG_PATH)}
    except (OSError, AttributeError):
      return {"ok": False, "path": str(LOG_PATH)}

  def get_clients(self) -> Dict[str, Any]:
    if not self.runner.is_running():
      return {"ok": False, "error": "Server not running"}
    url = f"http://{self.host}:{self.config['port']}/api/clients"
    try:
      req = urllib.request.Request(
        url,
        headers={
          "User-Agent": "PixNest-Desktop",
          "X-Pixnest-Internal": "desktop",
        },
      )
      with urllib.request.urlopen(req, timeout=2) as resp:  # noqa: S310
        data = json.load(resp)
        return {"ok": True, **data}
    except Exception as exc:  # noqa: BLE001
      return {"ok": False, "error": str(exc)}

  def login(self, username, password) -> Dict[str, Any]:
    url = f"http://{self.host}:{self.config['port']}/api/auth/login"
    payload = json.dumps({"username": username, "password": password}).encode("utf-8")
    try:
      req = urllib.request.Request(
        url,
        data=payload,
        headers={
          "Content-Type": "application/json",
          "User-Agent": "PixNest-Desktop",
        },
        method="POST"
      )
      with urllib.request.urlopen(req, timeout=5) as resp:
        data = json.load(resp)
        return {"ok": True, "user": data}
    except urllib.error.HTTPError as e:
      if e.code == 401:
        return {"ok": False, "error": "Invalid username or password"}
      return {"ok": False, "error": f"Server error: {e.code}"}
    except Exception as exc:
      return {"ok": False, "error": str(exc)}

  def register(self, username, password, full_name, email=None) -> Dict[str, Any]:
    url = f"http://{self.host}:{self.config['port']}/api/auth/register"
    payloads = [
      ("full_name", {
        "username": username,
        "password": password,
        "full_name": full_name,
      }),
      ("display_name", {
        "username": username,
        "password": password,
        "display_name": full_name,
      }),
    ]
    if email:
      for _, payload_data in payloads:
        payload_data["email"] = email

    def parse_registration_error(error: urllib.error.HTTPError) -> Dict[str, Any]:
      try:
          err_body = error.read().decode("utf-8")
          err_data = json.loads(err_body)
          detail = err_data.get("detail", f"Registration failed: {error.code}")
          # Handle Pydantic validation errors which return a list
          if isinstance(detail, list) and len(detail) > 0:
            error_msg = detail[0].get("msg", "validation error") if isinstance(detail[0], dict) else str(detail[0])
          else:
            error_msg = str(detail)
          return {"ok": False, "error": error_msg}
      except Exception:
          return {"ok": False, "error": f"Registration failed: {error.code}"}

    fallback_statuses = (400, 422)
    error_response = {"ok": False, "error": "Registration failed with all supported payload formats"}
    for _, payload_data in payloads:
      payload = json.dumps(payload_data).encode("utf-8")
      try:
        req = urllib.request.Request(
          url,
          data=payload,
          headers={
            "Content-Type": "application/json",
            "User-Agent": "PixNest-Desktop",
          },
          method="POST"
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
          data = json.load(resp)
          return {"ok": True, "user": data}
      except urllib.error.HTTPError as e:
        error_response = parse_registration_error(e)
        # Retry only for request-shape validation failures; server/runtime errors
        # will not be fixed by sending the alternate field name.
        if e.code not in fallback_statuses:
          return error_response
      except Exception as exc:
        return {"ok": False, "error": str(exc)}

    return error_response

  def forgot_password(self, username) -> Dict[str, Any]:
    return {"ok": True, "message": "Password reset instructions would be sent to your email. (Email verification is currently skipped)"}

  def select_folder(self) -> Dict[str, Any]:
    """Open native folder picker dialog."""
    try:
      import webview
      windows = webview.windows
      if windows:
        result = windows[0].create_file_dialog(webview.FOLDER_DIALOG)
        if result and len(result) > 0:
          return {"ok": True, "path": result[0]}
      return {"ok": False, "error": "No window available"}
    except Exception as e:
      return {"ok": False, "error": str(e)}

  def get_media_filters(self, user_id: str = None) -> Dict[str, Any]:
    db_path = self.config.get("database_path")
    if not db_path or not Path(db_path).exists():
        return {"years": []}
    
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        query = """
            SELECT DISTINCT strftime('%Y', created_date) as year 
            FROM media_items 
            WHERE status = 'completed'
        """
        params = []
        if user_id:
            query += " AND user_id = ?"
            params.append(user_id)
            
        query += " ORDER BY year DESC"
        
        cursor.execute(query, params)
        years = [row[0] for row in cursor.fetchall() if row[0]]
        
        conn.close()
        return {"years": years}
    except Exception as e:
        logging.error(f"Error getting filters: {e}")
        return {"years": []}

  def get_all_media(self, year: str = None, month: str = None, user_id: str = None) -> list[Dict[str, Any]]:
    db_path = self.config.get("database_path")
    if not db_path or not Path(db_path).exists():
        return []
    
    try:
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        # Query all media items, ordered by date
        query = """
            SELECT id, user_id, device_id, session_id, file_name, server_path, 
                   file_extension, file_size, content_hash, created_date, 
                   original_date, media_type, status, thumbnail_path, 
                   is_favorite, is_encrypted, tags
            FROM media_items
            WHERE status = 'completed'
        """
        params = []
        
        if user_id:
            query += " AND user_id = ?"
            params.append(user_id)

        if year and year != "All":
            query += " AND strftime('%Y', created_date) = ?"
            params.append(year)
        
        if month and month != "All":
            query += " AND strftime('%m', created_date) = ?"
            params.append(month)
            
        query += " ORDER BY created_date DESC LIMIT 500"
        
        cursor.execute(query, params)
        
        rows = cursor.fetchall()
        media = []
        for row in rows:
            item = dict(row)
            # Convert tags from JSON string if needed (SQLite stores JSON as string)
            if isinstance(item.get("tags"), str):
                try:
                    item["tags"] = json.loads(item["tags"])
                except:
                    item["tags"] = []
            media.append(item)
            
        conn.close()
        return media
    except Exception as e:
        logging.error(f"Error querying media: {e}")
        return []

  @staticmethod
  def _normalize(config: Dict[str, Any]) -> Dict[str, Any]:
    return {
      "database_path": str(Path(config.get("database_path", APP_SUPPORT_DIR / "pn-server.db")).expanduser()),
      "storage_path": str(Path(config.get("storage_path", APP_SUPPORT_DIR / "storage")).expanduser()),
      "port": int(config.get("port", 8000)),
      "auto_start": bool(config.get("auto_start", True)),
      "theme": str(config.get("theme", "dark")),
    }


def get_html_content() -> str:
  if hasattr(sys, "_MEIPASS"):
    html_path = Path(sys._MEIPASS) / "desktop" / "app" / "index.html"
  else:
    html_path = Path(__file__).parent / "index.html"
  
  return html_path.read_text(encoding="utf-8")


def build_html() -> str:
  default_docs = "http://127.0.0.1:8000/docs"
  logo_dark = LOGO_FULL_DARK or ""
  logo_light = LOGO_FULL_LIGHT or logo_dark
  logo_login = LOGO_LOGIN or logo_light
  icon_dark = LOGO_ICON_DARK or logo_dark
  icon_light = LOGO_ICON_LIGHT or logo_light

  template = get_html_content()

  return (
    template
    .replace("__APP_NAME__", APP_NAME)
    .replace("__LOGO_DARK__", logo_dark)
    .replace("__LOGO_LIGHT__", logo_light)
    .replace("__LOGO_LOGIN__", logo_login)
    .replace("__LOGO_ICON_DARK__", icon_dark)
    .replace("__LOGO_ICON_LIGHT__", icon_light)
    .replace("__DOCS__", default_docs)
  )


def main() -> None:
  ensure_app_dirs()
  setup_logging(LOG_PATH)
  config = load_config()
  runner = BackendRunner(SERVER_DIR, LOG_PATH)

  api = AppAPI(runner, config, save_config, runner.get_status)
  poller = HealthPoller(lambda: int(api.config["port"]), lambda status: setattr(runner, "status", status))

  if config.get("auto_start", True):
    runner.start(config)

  poller.start()

  if webview is None:
    try:
      while True:
        time.sleep(0.5)
    except KeyboardInterrupt:
      pass
    finally:
      poller.stop()
      runner.stop()
    return

  webview.create_window(f"{APP_NAME} Desktop", html=build_html(), js_api=api, width=600, height=600, resizable=True)
  webview.start(gui=None)
  runner.stop()
  poller.stop()


if __name__ == "__main__":
  main()
