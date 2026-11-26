from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_current_user, get_media_service
from app.models import User
from app.schemas import DeviceStatsResponse, SystemStatsResponse
from app.services.media import MediaBackupService

router = APIRouter(prefix="/stats", tags=["stats"])


@router.get("/device/{device_id}", response_model=DeviceStatsResponse)
async def device_stats(
    device_id: str,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> DeviceStatsResponse:
    device = await service.get_device(device_id)
    if device.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    return await service.device_stats(device_id)


@router.get("/system", response_model=SystemStatsResponse)
async def system_stats(
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> SystemStatsResponse:
    return await service.system_stats()
