import os
import sys
from pathlib import Path

# Ensure data files packaged by PyInstaller are discoverable via _MEIPASS
# and expose a base path to child processes if they need bundled resources.
if hasattr(sys, "_MEIPASS"):
    base_path = Path(sys._MEIPASS)
    os.environ.setdefault("PIXNEST_APP_BUNDLE", str(base_path))
    server_path = base_path / "server"
    if server_path.exists():
        os.environ.setdefault("PIXNEST_SERVER_DIR", str(server_path))
