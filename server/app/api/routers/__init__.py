from app.api.routers import auth, device, health, host, media, profile, session, stats
from app.api.routers import drives, intelligence, people

__all__ = [
    "auth",
    "device",
    "session",
    "media",
    "stats",
    "health",
    "host",
    "profile",
    "drives",
    "intelligence",
    "people",
]
