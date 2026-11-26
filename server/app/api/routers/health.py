from __future__ import annotations

from fastapi import APIRouter

from app.core.config import get_settings
from app.utils.time import utc_now

router = APIRouter(prefix="/health", tags=["health"])

_start_time = utc_now()
_settings = get_settings()


@router.get("", summary="Health check")
async def health() -> dict[str, object]:
    now = utc_now()
    uptime = (now - _start_time).total_seconds()
    return {
        "status": "ok",
        "timestamp": now.isoformat(),
        "uptime_seconds": int(uptime),
        "host_identifier": _settings.host_identifier,
        "host_name": _settings.host_name,
        "environment": _settings.environment,
    }
