from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import get_current_user, get_media_service
from app.models import User
from app.schemas import (
    DeviceMetadataUpdateRequest,
    DeviceRegistrationRequest,
    DeviceResponse,
    DeviceUpdateRequest,
)
from app.services.media import MediaBackupService

router = APIRouter(prefix="/device", tags=["device"])


@router.post("/register", response_model=DeviceResponse)
async def register_device(
    payload: DeviceRegistrationRequest,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> DeviceResponse:
    return await service.register_device(current_user, payload)


@router.get("/{device_id}", response_model=DeviceResponse)
async def get_device(
    device_id: str,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> DeviceResponse:
    device = await service.get_device(device_id)
    if device.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    return device


@router.get("", response_model=list[DeviceResponse])
async def list_devices(
    include_deleted: bool = Query(False),
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> list[DeviceResponse]:
    return await service.list_devices(current_user.id, include_deleted=include_deleted)


@router.put("/{device_id}/settings", response_model=DeviceResponse)
async def update_device(
    device_id: str,
    payload: DeviceUpdateRequest,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> DeviceResponse:
    device = await service.get_device(device_id)
    if device.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    return await service.update_device_settings(device_id, payload)


@router.delete("/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_device(
    device_id: str,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> None:
    device = await service.get_device(device_id)
    if device.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    await service.delete_device(current_user, device_id)


@router.patch("/{device_id}/metadata", response_model=DeviceResponse)
async def update_device_metadata(
    device_id: str,
    payload: DeviceMetadataUpdateRequest,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> DeviceResponse:
    device = await service.get_device(device_id)
    if device.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    try:
        return await service.update_device_metadata(current_user, device_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/{device_id}/restore", response_model=DeviceResponse)
async def restore_device(
    device_id: str,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> DeviceResponse:
    try:
        restored = await service.restore_device(current_user, device_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    if restored.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    return restored
