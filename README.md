# PixNest for Windows

PixNest for Windows is the Windows desktop companion to the PixNest macOS app. It uses the same desktop interface and backend features, including server controls, settings, account setup, connected-client status, media library, timeline, people, drive management, theme selection, and log access.

The app runs its local PixNest backend and opens the same configuration window. The backend is included in this repository so Windows builds can be created from a single checkout.

## Build on Windows

Requirements: Windows 10 or 11, Python 3.13, and the Microsoft Edge WebView2 Runtime (included with current Windows versions).

From PowerShell at the repository root:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\desktop\build_windows.ps1
```

The script creates a portable `dist\PixNest` folder. Launch `dist\PixNest\PixNest.exe`. You can zip the folder to distribute it. The GitHub Actions Windows workflow builds and publishes the folder as a workflow artifact.

## Local development

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
python -m pip install .\server
python .\desktop\app\main.py
```

Face analysis is included when its native Windows dependencies install successfully; otherwise, the build continues with that optional feature disabled. The app stores its configuration, database, logs, thumbnails, and default media storage in `%APPDATA%\PixNest`. The port defaults to `8000`; the web app is available at `http://127.0.0.1:8000` when the backend is running.

## Repository layout

- `desktop/app/` — shared PixNest desktop window and interface
- `server/` — bundled PixNest backend source
- `desktop/build_windows.ps1` — PyInstaller portable-folder build
- `.github/workflows/build-windows.yml` — Windows release build

The source UI is shared with the macOS app to keep the feature set and appearance aligned.
