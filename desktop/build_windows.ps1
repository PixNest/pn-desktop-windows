$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root

if (-not (Test-Path ".\server\run_desktop.py")) {
    throw "The bundled server source is missing: server\run_desktop.py"
}

if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    py -3.13 -m venv .venv
}
$Python = (Resolve-Path ".\.venv\Scripts\python.exe").Path
& $Python -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "Could not upgrade pip" }
& $Python -m pip install -e . .\server
if ($LASTEXITCODE -ne 0) { throw "Could not install PixNest dependencies" }

$FaceRecognitionAvailable = $false
& $Python -m pip install face_recognition
if ($LASTEXITCODE -eq 0) {
    $FaceRecognitionAvailable = $true
} else {
    Write-Warning "face_recognition could not be installed; PixNest will run with face analysis disabled."
}

$Icon = Join-Path $Root "desktop\icons\pixnest.ico"
& $Python -c "from PIL import Image; Image.open(r'desktop\icons\logo_only_square_blue.png').convert('RGBA').save(r'desktop\icons\pixnest.ico', format='ICO', sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])"
if ($LASTEXITCODE -ne 0) { throw "Could not create the Windows application icon" }

$PyInstallerArgs = @(
    "--noconfirm", "--clean", "--windowed", "--onedir",
    "--name", "PixNest",
    "--icon", $Icon,
    "--collect-all", "fastapi",
    "--collect-all", "starlette",
    "--collect-all", "uvicorn",
    "--collect-all", "anyio",
    "--collect-all", "jose",
    "--collect-all", "email_validator",
    "--collect-all", "passlib",
    "--collect-all", "websockets",
    "--collect-all", "httptools",
    "--collect-all", "pydantic",
    "--collect-all", "pydantic_settings",
    "--collect-all", "aiofiles",
    "--collect-all", "python_multipart",
    "--collect-all", "sqlalchemy",
    "--collect-all", "aiosqlite",
    "--collect-all", "PIL",
    "--collect-all", "zeroconf",
    "--collect-all", "cryptography",
    "--collect-all", "keyring",
    "--collect-all", "watchdog",
    "--collect-submodules", "PIL",
    "--hidden-import", "greenlet",
    "--hidden-import", "numpy",
    "--hidden-import", "aiosqlite",
    "--hidden-import", "sqlalchemy.dialects.sqlite.aiosqlite",
    "--hidden-import", "passlib.handlers.pbkdf2",
    "--hidden-import", "passlib.handlers.bcrypt",
    "--runtime-hook", "desktop/pyinstaller_hooks/runtime_paths.py",
    "--add-data", "desktop/icons;desktop/icons",
    "--add-data", "desktop/app/index.html;desktop/app",
    "--add-data", "server;server",
    "desktop/app/main.py"
)
if ($FaceRecognitionAvailable) {
    $PyInstallerArgs += @("--collect-all", "face_recognition", "--hidden-import", "dlib")
}
& $Python -m PyInstaller @PyInstallerArgs
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }

Write-Host "Build complete: $Root\dist\PixNest\PixNest.exe"
