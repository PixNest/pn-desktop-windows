from __future__ import annotations

import asyncio
import os
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import AsyncGenerator

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings


@pytest.fixture(scope="session")
def event_loop() -> Iterator[asyncio.AbstractEventLoop]:
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture()
async def client(tmp_path: Path) -> AsyncGenerator[AsyncClient, None]:
    database_path = tmp_path / "test.db"
    storage_path = tmp_path / "storage"

    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{database_path}"
    os.environ["STORAGE_BASE_PATH"] = str(storage_path)
    get_settings.cache_clear()  # type: ignore[attr-defined]

    from app.db.init_db import init_db
    from app.db.session import reset_engine
    from app.main import app

    await reset_engine()
    await init_db()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    if database_path.exists():
        database_path.unlink()
    if storage_path.exists():
        shutil.rmtree(storage_path, ignore_errors=True)
