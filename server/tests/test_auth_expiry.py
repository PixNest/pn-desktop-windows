from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.core.config import get_settings
from app.utils.time import utc_now


@pytest.mark.asyncio
async def test_access_token_expiry_matches_settings(client):
    settings = get_settings()

    response = await client.post(
        "/api/auth/register",
        json={
            "username": "expiry_user",
            "email": "expiry_user@example.com",
            "password": "ExpiryPass123",
        },
    )
    assert response.status_code == 200
    data = response.json()

    expires_at = datetime.fromisoformat(data["expires_at"])
    now = utc_now()
    lifetime = settings.jwt_access_token_expires_minutes

    assert expires_at - now >= timedelta(minutes=lifetime - 1)
