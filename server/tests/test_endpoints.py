from __future__ import annotations

import base64
import os
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

import pytest
from httpx import AsyncClient
from PIL import Image

SAMPLE_IMAGE_BASE64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABAQMAAAAl21bKAAAAA1BMVEUAAACnej3aAAAAAXRSTlMAQObYZgAAAApJREFUCNdjYAAAAAIAAeIhvDMAAAAASUVORK5CYII="
)
SAMPLE_IMAGE_BYTES = base64.b64decode(SAMPLE_IMAGE_BASE64)


def _make_png_bytes(seed: int = 1) -> bytes:
    color = (
        max((seed * 53) % 255, 1),
        max((seed * 97) % 255, 1),
        max((seed * 193) % 255, 1),
    )
    image = Image.new("RGB", (2, 2), color)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


async def _register_user_with_headers(
    client: AsyncClient, username: str
) -> tuple[str, dict[str, str]]:
    response = await client.post(
        "/api/auth/register",
        json={
            "username": username,
            "email": f"{username}@example.com",
            "password": "SecretPass123",
        },
    )
    assert response.status_code == 200
    tokens = response.json()
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    return tokens["user_id"], headers


async def _register_device(
    client: AsyncClient,
    headers: dict[str, str],
    *,
    device_name: str,
) -> dict:
    response = await client.post(
        "/api/device/register",
        json={
            "device_name": device_name,
            "device_model": f"{device_name} Model",
            "device_identifier": f"{device_name.lower()}-identifier",
        },
        headers=headers,
    )
    assert response.status_code == 200
    return response.json()


async def _start_session(
    client: AsyncClient, headers: dict[str, str], device_id: str
) -> str:
    response = await client.post(
        "/api/session/start",
        json={"device_id": device_id, "session_info": {"device_name": "Test Device"}},
        headers=headers,
    )
    assert response.status_code == 200
    return response.json()["id"]


async def _upload_sample_media(
    client: AsyncClient,
    headers: dict[str, str],
    session_id: str,
    *,
    filename: str,
    seed: int,
) -> dict:
    files = {"file": (filename, _make_png_bytes(seed), "image/png")}
    response = await client.post(
        f"/api/media/upload/{session_id}",
        files=files,
        headers=headers,
    )
    assert response.status_code == 200
    return response.json()


@pytest.mark.asyncio
async def test_full_backup_flow(client: AsyncClient) -> None:
    # Register user
    register_response = await client.post(
        "/api/auth/register",
        json={
            "username": "alice",
            "email": "alice@example.com",
            "password": "SecretPass123",
        },
    )
    assert register_response.status_code == 200
    tokens = register_response.json()
    access_token = tokens["access_token"]

    headers = {"Authorization": f"Bearer {access_token}"}

    # Register device
    device_response = await client.post(
        "/api/device/register",
        json={
            "device_name": "Pixel 8",
            "device_model": "Google Pixel 8",
        },
        headers=headers,
    )
    assert device_response.status_code == 200
    device = device_response.json()
    device_id = device["id"]

    # Start session
    session_response = await client.post(
        "/api/session/start",
        json={"device_id": device_id, "session_info": {"device_name": "Pixel 8"}},
        headers=headers,
    )
    assert session_response.status_code == 200
    session_id = session_response.json()["id"]

    # Upload image (1x1 PNG)
    files = {"file": ("test.png", SAMPLE_IMAGE_BYTES, "image/png")}
    upload_response = await client.post(
        f"/api/media/upload/{session_id}",
        files=files,
        headers=headers,
    )
    assert upload_response.status_code == 200
    media_id = upload_response.json()["id"]

    storage_root = Path(os.environ["STORAGE_BASE_PATH"])
    media_path = Path(upload_response.json()["server_path"])
    assert media_path.exists()
    relative_parts = media_path.relative_to(storage_root).parts
    assert len(relative_parts) >= 5
    user_dir, year, month, day = relative_parts[:4]
    assert user_dir.endswith(device["user_id"])
    today = datetime.now(timezone.utc).date()
    assert year == f"{today.year:04d}"
    assert month == f"{today.month:02d}"
    assert day == f"{today.day:02d}"

    duplicate_response = await client.post(
        f"/api/media/upload/{session_id}",
        files=files,
        headers=headers,
    )
    assert duplicate_response.status_code == 200
    assert duplicate_response.json()["id"] == media_id

    # List media for device
    media_list_response = await client.get(f"/api/media/device/{device_id}", headers=headers)
    assert media_list_response.status_code == 200
    media_items = media_list_response.json()
    assert len(media_items) == 1
    assert media_items[0]["id"] == media_id

    # Fetch thumbnail
    thumb_response = await client.get(f"/api/media/{media_id}/thumbnail", headers=headers)
    assert thumb_response.status_code == 200
    assert thumb_response.headers["content-type"].startswith("image/")

    # Device stats
    stats_response = await client.get(f"/api/stats/device/{device_id}", headers=headers)
    assert stats_response.status_code == 200
    stats = stats_response.json()
    assert stats["successful_backups"] == 1

    # System stats
    system_stats_response = await client.get("/api/stats/system", headers=headers)
    assert system_stats_response.status_code == 200
    system_stats = system_stats_response.json()
    assert system_stats["total_devices"] == 1
    assert system_stats["total_media_items"] >= 1

    # Delete media
    delete_response = await client.delete(f"/api/media/{media_id}", headers=headers)
    assert delete_response.status_code == 204

    # Delete device
    delete_device_response = await client.delete(f"/api/device/{device_id}", headers=headers)
    assert delete_device_response.status_code == 204


@pytest.mark.asyncio
async def test_host_binding_flow(client: AsyncClient) -> None:
    register_response = await client.post(
        "/api/auth/register",
        json={
            "username": "bob",
            "email": "bob@example.com",
            "password": "SecretPass123",
        },
    )
    assert register_response.status_code == 200
    tokens = register_response.json()
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    host_info_response = await client.get("/api/host/info")
    assert host_info_response.status_code == 200
    host_info = host_info_response.json()
    assert host_info["host_identifier"]

    binding_response = await client.get("/api/host/binding", headers=headers)
    assert binding_response.status_code == 200
    binding = binding_response.json()
    assert binding["bound"] is False

    bind_request = {
        "host_identifier": host_info["host_identifier"],
        "host_address": "http://192.168.1.2:8000",
    }
    bind_response = await client.post("/api/host/binding", json=bind_request, headers=headers)
    assert bind_response.status_code == 200
    new_binding = bind_response.json()
    assert new_binding["bound"] is True
    assert new_binding["host_identifier"] == host_info["host_identifier"]

    verify_binding = await client.get("/api/host/binding", headers=headers)
    assert verify_binding.status_code == 200
    verify_payload = verify_binding.json()
    assert verify_payload["bound"] is True

    unbind_response = await client.delete("/api/host/binding", headers=headers)
    assert unbind_response.status_code == 204

    final_binding = await client.get("/api/host/binding", headers=headers)
    assert final_binding.status_code == 200
    assert final_binding.json()["bound"] is False


@pytest.mark.asyncio
async def test_album_crud_endpoints(client: AsyncClient) -> None:
    _, headers = await _register_user_with_headers(client, "albumuser")
    device = await _register_device(client, headers, device_name="Album Device")
    session_id = await _start_session(client, headers, device["id"])
    media = await _upload_sample_media(
        client, headers, session_id, filename="album.png", seed=1
    )

    create_response = await client.post(
        "/api/media/albums",
        json={"name": "Weekend Trip", "description": "Favorites"},
        headers=headers,
    )
    assert create_response.status_code == 200
    album = create_response.json()

    add_response = await client.post(
        f"/api/media/albums/{album['id']}/items",
        json={"media_ids": [media["id"]]},
        headers=headers,
    )
    assert add_response.status_code == 200
    assert media["id"] in add_response.json()["media_ids"]

    fetched = await client.get(f"/api/media/albums/{album['id']}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["media_ids"] == [media["id"]]

    removed = await client.delete(
        f"/api/media/albums/{album['id']}/items/{media['id']}", headers=headers
    )
    assert removed.status_code == 200
    assert removed.json()["media_ids"] == []

    delete_album = await client.delete(f"/api/media/albums/{album['id']}", headers=headers)
    assert delete_album.status_code == 204


@pytest.mark.asyncio
async def test_resumable_upload_flow(client: AsyncClient) -> None:
    _, headers = await _register_user_with_headers(client, "resumableuser")
    device = await _register_device(client, headers, device_name="Resumable Device")
    session_id = await _start_session(client, headers, device["id"])

    chunk = b"0" * (64 * 1024)
    payload = {
        "session_id": session_id,
        "file_name": "video.mp4",
        "total_size": len(chunk),
        "chunk_size": len(chunk),
        "metadata": {
            "captured_at": "2024-02-10T12:00:00Z",
            "category": "clip",
        },
    }
    start_response = await client.post(
        "/api/media/resumable/start", json=payload, headers=headers
    )
    assert start_response.status_code == 200
    upload_id = start_response.json()["upload_id"]

    files = {"chunk": ("chunk.bin", chunk, "application/octet-stream")}
    chunk_response = await client.put(
        f"/api/media/resumable/{upload_id}/chunk",
        files=files,
        headers=headers,
    )
    assert chunk_response.status_code == 200
    assert chunk_response.json()["uploaded_bytes"] == len(chunk)

    complete_response = await client.post(
        f"/api/media/resumable/{upload_id}/complete", headers=headers
    )
    assert complete_response.status_code == 200
    media_id = complete_response.json()["id"]

    status_response = await client.get(
        f"/api/media/resumable/{upload_id}", headers=headers
    )
    assert status_response.status_code == 200
    assert status_response.json()["status"] == "completed"

    hashes_response = await client.get("/api/media/hashes", headers=headers)
    assert hashes_response.status_code == 200
    hashes = hashes_response.json()
    assert hashes["total"] >= 1
    assert any(item["media_id"] == media_id for item in hashes["items"])


@pytest.mark.asyncio
async def test_media_hash_listing_pagination(client: AsyncClient) -> None:
    _, headers = await _register_user_with_headers(client, "hashuser")
    device = await _register_device(client, headers, device_name="Hash Device")
    session_id = await _start_session(client, headers, device["id"])

    await _upload_sample_media(
        client, headers, session_id, filename="hash-one.png", seed=10
    )
    await _upload_sample_media(
        client, headers, session_id, filename="hash-two.png", seed=20
    )

    first_page = await client.get(
        "/api/media/hashes", params={"limit": 1}, headers=headers
    )
    assert first_page.status_code == 200
    first_payload = first_page.json()
    assert len(first_payload["items"]) == 1
    assert first_payload["next_cursor"] is not None

    second_page = await client.get(
        "/api/media/hashes",
        params={"limit": 1, "cursor": first_payload["next_cursor"]},
        headers=headers,
    )
    assert second_page.status_code == 200
    second_payload = second_page.json()
    assert len(second_payload["items"]) == 1
    if second_payload["next_cursor"] is not None:
        assert isinstance(second_payload["next_cursor"], str)
    assert first_payload["items"][0]["media_id"] != second_payload["items"][0]["media_id"]


@pytest.mark.asyncio
async def test_device_media_pagination(client: AsyncClient) -> None:
    _, headers = await _register_user_with_headers(client, "devicepager")
    device = await _register_device(client, headers, device_name="Pager Device")
    session_id = await _start_session(client, headers, device["id"])

    uploaded_ids: list[str] = []
    for idx in range(3):
        media = await _upload_sample_media(
            client,
            headers,
            session_id,
            filename=f"pager-{idx}.png",
            seed=idx + 1,
        )
        uploaded_ids.append(media["id"])

    first_page = await client.get(
        f"/api/media/device/{device['id']}",
        params={"page": 1, "page_size": 2},
        headers=headers,
    )
    assert first_page.status_code == 200
    first_items = first_page.json()
    assert len(first_items) == 2

    second_page = await client.get(
        f"/api/media/device/{device['id']}",
        params={"page": 2, "page_size": 2},
        headers=headers,
    )
    assert second_page.status_code == 200
    second_items = second_page.json()
    assert len(second_items) == 1

    seen = {item["id"] for item in first_items + second_items}
    assert set(uploaded_ids) == seen


@pytest.mark.asyncio
async def test_media_search_pagination(client: AsyncClient) -> None:
    _, headers = await _register_user_with_headers(client, "searchpager")
    device = await _register_device(client, headers, device_name="Search Device")
    session_id = await _start_session(client, headers, device["id"])

    labels = ["alpha", "beta", "gamma"]
    for idx, label in enumerate(labels):
        await _upload_sample_media(
            client,
            headers,
            session_id,
            filename=f"pagetest-{label}.png",
            seed=idx + 10,
        )

    first_page = await client.post(
        "/api/media/search",
        params={"page": 1, "page_size": 2},
        json={"query": "pagetest"},
        headers=headers,
    )
    assert first_page.status_code == 200
    first_payload = first_page.json()
    assert first_payload["total"] == 3
    assert len(first_payload["items"]) == 2

    second_page = await client.post(
        "/api/media/search",
        params={"page": 2, "page_size": 2},
        json={"query": "pagetest"},
        headers=headers,
    )
    assert second_page.status_code == 200
    second_payload = second_page.json()
    assert second_payload["total"] == 3
    assert len(second_payload["items"]) == 1

    returned_names = {
        item["file_name"] for item in [*first_payload["items"], *second_payload["items"]]
    }
    for label in labels:
        assert f"pagetest-{label}.png" in returned_names
