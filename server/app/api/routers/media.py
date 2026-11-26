from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import FileResponse

from app.api.deps import get_current_user, get_media_service
from app.models import User
from app.schemas import (
    AlbumAddItemsRequest,
    AlbumCreateRequest,
    AlbumResponse,
    FolderListResponse,
    MediaFavoriteRequest,
    MediaHashListResponse,
    MediaMetadata,
    MediaResponse,
    MediaSearchFilters,
    MediaSearchResponse,
    MediaTagUpdateRequest,
    ResumableChunkResponse,
    ResumableUploadStartRequest,
    ResumableUploadStartResponse,
    RetryHintsResponse,
)
from app.services.media import MediaBackupService

router = APIRouter(prefix="/media", tags=["media"])


@router.post("/upload/{session_id}", response_model=MediaResponse)
async def upload_media(
    session_id: str,
    file: UploadFile = File(...),
    metadata_json: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> MediaResponse:
    metadata: MediaMetadata | None = None
    if metadata_json:
        try:
            metadata = MediaMetadata(**json.loads(metadata_json))
        except (json.JSONDecodeError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid metadata"
            ) from exc

    session = await service.get_session(session_id)
    if session.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

    return await service.upload_media(session_id, file, metadata)


@router.get("/hashes", response_model=MediaHashListResponse)
async def list_media_hashes(
    limit: int = Query(500, ge=1, le=5000),
    cursor: str | None = Query(None),
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> MediaHashListResponse:
    try:
        return await service.list_media_hashes(current_user.id, limit=limit, cursor=cursor)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/folders", response_model=FolderListResponse)
async def list_folders(
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> FolderListResponse:
    return await service.list_folders(current_user.id)


@router.get("/folders/{folder_name}/media", response_model=MediaSearchResponse)
async def list_folder_media(
    folder_name: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> MediaSearchResponse:
    filters = MediaSearchFilters(folder_name=folder_name)
    return await service.search_media_advanced(current_user.id, filters, page, page_size)


@router.get("/{media_id}", response_model=MediaResponse)
async def get_media_item(
    media_id: str,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> MediaResponse:
    media = await service.get_media(media_id)
    if media.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found")
    return media


@router.get("/device/{device_id}", response_model=list[MediaResponse])
async def list_device_media(
    device_id: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> list[MediaResponse]:
    device = await service.get_device(device_id)
    if device.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    return await service.list_media_for_device(device_id, page=page, page_size=page_size)


@router.delete("/{media_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_media_item(
    media_id: str,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> None:
    media = await service.get_media(media_id)
    if media.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found")
    await service.delete_media(media_id)


@router.patch("/{media_id}/favorite", response_model=MediaResponse)
async def update_favorite(
    media_id: str,
    payload: MediaFavoriteRequest,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> MediaResponse:
    media = await service.get_media(media_id)
    if media.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found")
    return await service.update_media_favorite(media_id, current_user, payload)


@router.patch("/{media_id}/tags", response_model=MediaResponse)
async def update_tags(
    media_id: str,
    payload: MediaTagUpdateRequest,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> MediaResponse:
    media = await service.get_media(media_id)
    if media.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found")
    return await service.update_media_tags(media_id, current_user, payload)


@router.get("/{media_id}/thumbnail")
async def get_thumbnail(
    media_id: str,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> Response:
    try:
        content = await service.get_thumbnail_content(media_id)
        return Response(content=content, media_type="image/jpeg")
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/{media_id}/file")
async def get_media_file(
    media_id: str,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> Response:
    try:
        media = await service.get_media(media_id)
        if media.user_id != current_user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found")
        
        content = await service.get_media_content(media_id)
        # Determine media type from extension
        media_type = "image/jpeg"
        ext = media.file_extension.lower()
        if ext in [".mp4", ".mov", ".m4v", ".avi"]:
            media_type = "video/mp4"
        elif ext in [".png"]:
            media_type = "image/png"
        elif ext in [".gif"]:
            media_type = "image/gif"
        
        return Response(
            content=content, 
            media_type=media_type,
            headers={
                "Content-Disposition": f'inline; filename="{media.file_name}"',
                "Accept-Ranges": "bytes"
            }
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/device/{device_id}/search", response_model=list[MediaResponse])
async def search_media(
    device_id: str,
    query: Optional[str] = None,
    from_date: Optional[datetime] = None,
    to_date: Optional[datetime] = None,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> list[MediaResponse]:
    device = await service.get_device(device_id)
    if device.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    return await service.search_media(device_id, query=query, from_date=from_date, to_date=to_date)


@router.get("/device/{device_id}/date-range", response_model=list[MediaResponse])
async def media_by_date_range(
    device_id: str,
    from_date: datetime,
    to_date: datetime,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> list[MediaResponse]:
    device = await service.get_device(device_id)
    if device.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    return await service.search_media(device_id, from_date=from_date, to_date=to_date)


@router.post("/search", response_model=MediaSearchResponse)
async def search_media_advanced_endpoint(
    filters: MediaSearchFilters,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> MediaSearchResponse:
    return await service.search_media_advanced(
        current_user.id, filters, page=page, page_size=page_size
    )


@router.get("/albums", response_model=list[AlbumResponse])
async def list_albums(
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> list[AlbumResponse]:
    return await service.list_albums(current_user.id)


@router.post("/albums", response_model=AlbumResponse)
async def create_album(
    payload: AlbumCreateRequest,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> AlbumResponse:
    return await service.create_album(current_user.id, payload)


@router.get("/albums/{album_id}", response_model=AlbumResponse)
async def get_album(
    album_id: str,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> AlbumResponse:
    try:
        return await service.get_album(current_user.id, album_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.delete("/albums/{album_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_album(
    album_id: str,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> None:
    try:
        await service.delete_album(current_user.id, album_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/albums/{album_id}/items", response_model=AlbumResponse)
async def add_album_items(
    album_id: str,
    payload: AlbumAddItemsRequest,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> AlbumResponse:
    try:
        return await service.add_media_to_album(current_user.id, album_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete("/albums/{album_id}/items/{media_id}", response_model=AlbumResponse)
async def remove_album_item(
    album_id: str,
    media_id: str,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> AlbumResponse:
    try:
        return await service.remove_media_from_album(current_user.id, album_id, media_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/resumable/start", response_model=ResumableUploadStartResponse)
async def start_resumable_upload(
    payload: ResumableUploadStartRequest,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> ResumableUploadStartResponse:
    return await service.start_resumable_upload(current_user, payload)


@router.put("/resumable/{upload_id}/chunk", response_model=ResumableChunkResponse)
async def upload_resumable_chunk(
    upload_id: str,
    chunk: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> ResumableChunkResponse:
    return await service.upload_resumable_chunk(current_user, upload_id, chunk)


@router.post("/resumable/{upload_id}/complete", response_model=MediaResponse)
async def complete_resumable_upload(
    upload_id: str,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> MediaResponse:
    try:
        return await service.complete_resumable_upload(current_user, upload_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/resumable/{upload_id}", response_model=ResumableChunkResponse)
async def get_resumable_status(
    upload_id: str,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> ResumableChunkResponse:
    try:
        return await service.get_resumable_upload_status(current_user, upload_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/retry-hints", response_model=RetryHintsResponse)
async def get_retry_hints(
    service: MediaBackupService = Depends(get_media_service),
) -> RetryHintsResponse:
    return service.get_retry_hints()
