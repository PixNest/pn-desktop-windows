from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_refresh_token_flow(client):
    # Register user (also returns initial tokens)
    register_resp = await client.post(
        "/api/auth/register",
        json={
            "username": "refresh_user",
            "email": "refresh_user@example.com",
            "password": "RefreshPass123",
        },
    )
    assert register_resp.status_code == 200
    initial = register_resp.json()
    refresh_token = initial["refresh_token"]

    # Call refresh endpoint
    refresh_resp = await client.post(
        "/api/auth/refresh", json={"refresh_token": refresh_token}
    )
    assert refresh_resp.status_code == 200
    refreshed = refresh_resp.json()

    # Ensure refresh token rotated and expiry extended (access token may remain identical if generated within same timestamp)
    assert refreshed["refresh_token"] != refresh_token
    assert refreshed["expires_at"] > initial["expires_at"]
