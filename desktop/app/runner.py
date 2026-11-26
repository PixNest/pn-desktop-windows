from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
import importlib.util
import urllib.request
from contextlib import suppress
from pathlib import Path
from typing import Dict

from .config import APP_SUPPORT_DIR, DEFAULT_CONFIG
from .security import get_or_create_master_secret

# Hint PyInstaller to bundle server dependencies that are otherwise only loaded dynamically.
if False:  # pragma: no cover
    import fastapi  # type: ignore
    import starlette  # type: ignore
    import uvicorn  # type: ignore
    import sqlalchemy  # type: ignore
    import email_validator  # type: ignore
    import pydantic  # type: ignore
    import pydantic_settings  # type: ignore
    import passlib  # type: ignore
    import jose  # type: ignore
    import PIL  # type: ignore
    import aiofiles  # type: ignore
    import aiosqlite  # type: ignore


class BackendRunner:
    # Prevent pywebview RPC introspection from recursing into this object, which triggers
    # attribute access errors on pathlib internals.
    _serializable = False

    def __init__(self, server_dir: Path, log_path: Path) -> None:
        self.server_dir = server_dir
        self.log_path = log_path
        self.process: subprocess.Popen | None = None
        self.lock = threading.Lock()
        self.log_file_handle = None
        self.status: str = "stopped"
        self._thread: threading.Thread | None = None
        self._uvicorn_server = None
        self._desktop_app_modules: Dict[str, object] = {}
        self._last_config: Dict | None = None

    def _build_env(self, config: Dict) -> Dict:
        env = os.environ.copy()
        # Bind to all interfaces by default so remote clients can reach the server.
        host = os.environ.get("PIXNEST_HOST", "0.0.0.0")
        
        # Get master secret from operating system credential store
        master_secret = get_or_create_master_secret()

        env.update(
            {
                "DATABASE_URL": f"sqlite+aiosqlite:///{Path(config['database_path']).as_posix()}",
                "STORAGE_BASE_PATH": config["storage_path"],
                "PORT": str(config["port"]),
                "PIXNEST_PORT": str(config["port"]),
                "HOST": host,
                "PIXNEST_HOST": host,
                "PIXNEST_LOG_PATH": str(self.log_path),
                "THUMBNAILS_CACHE_DIR": str(APP_SUPPORT_DIR / "thumbnails"),
                "ENCRYPTION_MASTER_SECRET": master_secret,
            }
        )
        return env

    def start(self, config: Dict) -> None:
        with self.lock:
            self.stop_locked()
            if not self.server_dir.exists():
                logging.error("server/ directory not found at %s. Run `git submodule update --init --recursive`.", self.server_dir)
                self.status = "error"
                return
            script_path = self.server_dir / "run_desktop.py"
            if not script_path.exists():
                logging.error("run_desktop.py not found at %s", script_path)
                self.status = "error"
                return
            self.status = "starting"
            self._last_config = dict(config)
            logging.info("Starting backend from %s on port %s", self.server_dir, config.get("port"))
            self.log_file_handle = self._open_log()
            if getattr(sys, "frozen", False):
                self._start_inprocess(config)
            else:
                self._start_subprocess(config, script_path)

    def stop_locked(self) -> None:
        # Prefer shutting down in-process server if running, else terminate subprocess.
        if self._uvicorn_server is not None:
            self._uvicorn_server.should_exit = True
            self._uvicorn_server.force_exit = True
            if self._thread:
                self._thread.join(timeout=10)
            self._uvicorn_server = None
            self._thread = None
            if self._desktop_app_modules:
                # Restore desktop modules to avoid side effects after embedded server stop.
                for name in list(sys.modules):
                    if name == "app" or name.startswith("app."):
                        sys.modules.pop(name, None)
                sys.modules.update(self._desktop_app_modules)
                self._desktop_app_modules = {}
            self._close_log()
            self.status = "stopped"
        if self.process is not None:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
            self.process = None
            self._close_log()
        self.status = "stopped"

        # If something else is still serving on the configured port, surface a warning so
        # we can tell the UI the stop request did not actually bring the service down.
        if self._port_still_responding():
            logging.warning(
                "Backend still responding on port %s after stop; another process may be running.",
                self._last_config.get("port") if self._last_config else "unknown",
            )

    def stop(self) -> None:
        with self.lock:
            self.stop_locked()

    def restart(self, config: Dict) -> None:
        self.start(config)

    def is_running(self) -> bool:
        if self._uvicorn_server is not None:
            return not self._uvicorn_server.should_exit
        return self.process is not None and self.process.poll() is None

    def _open_log(self):
        APP_SUPPORT_DIR.mkdir(parents=True, exist_ok=True)
        return open(self.log_path, "a", buffering=1)

    def _close_log(self):
        try:
            if self.log_file_handle:
                self.log_file_handle.close()
        finally:
            self.log_file_handle = None

    def get_status(self) -> str:
        if self.is_running():
            return "running"
        if self.status == "starting":
            return "starting"
        return self.status

    def _port_still_responding(self) -> bool:
        if not self._last_config or "port" not in self._last_config:
            return False
        try:
            port = int(self._last_config["port"])
        except Exception:
            return False
        url = f"http://127.0.0.1:{port}/api/health"
        try:
            with urllib.request.urlopen(url, timeout=1.5) as resp:
                return resp.status == 200
        except Exception:
            return False

    def _start_subprocess(self, config: Dict, script_path: Path) -> None:
        cmd = [sys.executable, str(script_path)]
        try:
            self.process = subprocess.Popen(
                cmd,
                cwd=self.server_dir,
                env=self._build_env(config),
                stdout=self.log_file_handle,
                stderr=self.log_file_handle,
            )
        except FileNotFoundError:
            logging.error("run_desktop.py not found in server/")
            self._close_log()
            self.process = None
            self.status = "error"

    def _start_inprocess(self, config: Dict) -> None:
        try:
            # Match the subprocess default: listen on all interfaces for LAN access.
            host = os.environ.get("PIXNEST_HOST", "0.0.0.0")
            # Ensure bundled server is importable ahead of the desktop package.
            if str(self.server_dir) not in sys.path:
                sys.path.insert(0, str(self.server_dir))

            # Update process env for app settings consumers.
            os.environ.update(self._build_env(config))

            import uvicorn
            from uvicorn import Config, Server

            app_pkg_path = self.server_dir / "app"
            app_main_path = app_pkg_path / "main.py"

            # Swap in the server package for the duration of the embedded server lifetime.
            self._desktop_app_modules = {k: v for k, v in sys.modules.items() if k == "app" or k.startswith("app.")}

            pkg_spec = importlib.util.spec_from_file_location(
                "app", app_pkg_path / "__init__.py", submodule_search_locations=[str(app_pkg_path)]
            )
            if pkg_spec is None or pkg_spec.loader is None:
                raise ImportError(f"Unable to load server app package from {app_pkg_path}")

            pkg_module = importlib.util.module_from_spec(pkg_spec)
            sys.modules["app"] = pkg_module
            pkg_spec.loader.exec_module(pkg_module)

            main_spec = importlib.util.spec_from_file_location("app.main", app_main_path)
            if main_spec is None or main_spec.loader is None:
                raise ImportError(f"Unable to load server app module from {app_main_path}")

            main_module = importlib.util.module_from_spec(main_spec)
            sys.modules["app.main"] = main_module
            main_spec.loader.exec_module(main_module)

            uv_app = getattr(main_module, "app", None)
            if uv_app is None:
                raise ImportError("Loaded server app module but no `app` attribute found")

            uv_config = Config(app=uv_app, host=host, port=int(config["port"]), log_level="info")
            server = Server(uv_config)
            self._uvicorn_server = server

            def _run_server():
                with suppress(Exception):
                    server.run()

            self._thread = threading.Thread(target=_run_server, daemon=True)
            self._thread.start()
        except Exception:
            logging.exception("Failed to start embedded uvicorn server")
            self._close_log()
            self._uvicorn_server = None
            self._thread = None
            self.status = "error"
