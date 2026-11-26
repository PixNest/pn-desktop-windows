# Photo & Video Backup API (FastAPI)

[![Code style: black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/psf/black)
[![Imports: isort](https://img.shields.io/badge/%20imports-isort-%231674b1?style=flat&labelColor=ef8336)](https://pycqa.github.io/isort/)
[![Linting: Pylance](https://img.shields.io/badge/linting-pylance-blue)](https://github.com/microsoft/pylance-release)

Python implementation of the CraftyCoder "PhotoVideoBackupAPI" service. The project mirrors the original feature set with a FastAPI stack (FastAPI, SQLAlchemy, async SQLite, JWT authentication, filesystem storage, thumbnail generation).

## Requirements

- Python 3.13 (CPython)
- SQLite (bundled with Python)

## Quickstart

```bash
python3.13 -m venv .venv
source .venv/bin/activate
pip install -e .[dev]
uvicorn app.main:app --reload
```

## API Docs

- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`
- Raw OpenAPI JSON: `http://localhost:8000/openapi.json`

Routers are grouped by tags (auth, media, albums, resumable uploads, host, stats, etc.) so the in-browser docs mirror the structure of `app/api/routers`.

### Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite+aiosqlite:///./photo_backup.db` | SQLAlchemy DSN |
| `JWT_SECRET_KEY` | `change-me-to-a-long-random-string` | Symmetric key for JWT |
| `STORAGE_BASE_PATH` | `$HOME/MediaBackup` | Root directory for media |
| `HOST_IDENTIFIER` | `pixnest-host` | Unique ID broadcast to clients |
| `HOST_NAME` | `PixNest Home Server` | Friendly host label |
| `HOST_DESCRIPTION` | `Self-hosted PixNest media hub` | Discovery description |

Create a `.env` file to override these values. Example:

```
DATABASE_URL=sqlite+aiosqlite:///./photo_backup.db
JWT_SECRET_KEY=super-secret-key
STORAGE_BASE_PATH=/data/pn-media
```

## Feature Coverage

- User registration/login with PBKDF2 password hashing
- JWT access + refresh tokens stored in DB
- Device registration, settings updates, statistics tracking
- Backup sessions with progress updates
- Media uploads with SHA256 hashing, thumbnail generation (Pillow)
- Resumable media uploads (`/api/media/resumable/*`) with chunk tracking
- Album CRUD + membership management
- Media listing, search (with pagination), deletion, streaming of thumbnails
- Device + system-wide statistics endpoints
- Lightweight health check endpoint (`GET /api/health`) for uptime monitoring
- Host discovery + single-host binding lifecycle (`/api/host/*`)
- Content-hash deduplication with per-user, date-based media storage layout

## Testing

```bash
pytest
```

Tests spin up the FastAPI app against an isolated SQLite database and now cover:

- Full backup flow (registration → upload → deletion)
- Host binding lifecycle
- Resumable upload start/chunk/complete behavior
- Album CRUD operations
- Media hash pagination + client sync helper
- Device/search pagination boundaries

## Linting & Formatting

The project standardizes on Ruff/Black for linting and formatting (configured for Python 3.13):

```bash
ruff check
ruff format  # optional auto-format
black .      # if you prefer Black's formatter
```

## Storage Layout

Uploaded media is stored beneath the configured `STORAGE_BASE_PATH` using a deterministic structure so backups stay organized and deduplication remains reliable:

```
<STORAGE_BASE_PATH>/<username>-<user_id>/YYYY/MM/DD/<generated_filename>
```

- The directory prefix combines a slugified username with the unique user ID to guarantee uniqueness and readability.
- Each upload day receives its own folder hierarchy (`year/month/day`).
- File content is hashed with SHA-256 (`content_hash`). If the same user uploads identical content again, the service skips the upload and returns the existing media metadata.

## Client-Side Duplicate Prevention

- `GET /api/media/hashes` returns a paginated view of every media hash for the authenticated user, making it easy for clients to maintain a local cache and skip uploads that already exist on the server.
- A small helper script lives at `scripts/hash_sync.py` and will keep a JSON cache up to date by walking the cursor-paginated API:

```bash
python scripts/hash_sync.py --base-url https://your-host --token <ACCESS_TOKEN> --output hashes.json
```

Run the script on demand (or schedule it) and consult the cached hashes before each upload to avoid sending duplicate files over the network.

## Project Structure

```
app/
	api/           # FastAPI routers and dependencies
	core/          # Config & security utilities
	db/            # Async SQLAlchemy engine + initialization
	models/        # ORM models and enums
	schemas/       # Pydantic request/response models
	services/      # Business logic for auth & media backup
	storage/       # Filesystem/thumbnails helpers
	utils/         # Shared helpers (IDs, pydantic helpers, media utils)
```

## Notes

- Video thumbnail generation is a placeholder; integrate FFmpeg if needed.
- For production use, swap SQLite for Postgres/MySQL by updating `DATABASE_URL`.
