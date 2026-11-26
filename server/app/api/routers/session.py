from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_current_user, get_media_service
from app.models import User
from app.schemas import BackupSessionResponse, BackupSessionUpdateRequest, StartSessionRequest
from app.services.media import MediaBackupService

router = APIRouter(prefix="/session", tags=["session"])


@router.post("/start", response_model=BackupSessionResponse)
async def start_session(
    payload: StartSessionRequest,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> BackupSessionResponse:
    try:
        return await service.start_session(current_user, payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/{session_id}", response_model=BackupSessionResponse)
async def get_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> BackupSessionResponse:
    try:
        session = await service.get_session(session_id)
        if session.user_id != current_user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
        return session
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.put("/{session_id}", response_model=BackupSessionResponse)
async def update_session(
    session_id: str,
    payload: BackupSessionUpdateRequest,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> BackupSessionResponse:
    try:
        session = await service.get_session(session_id)
        if session.user_id != current_user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
        return await service.update_session(session_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/device/{device_id}", response_model=list[BackupSessionResponse])
async def list_device_sessions(
    device_id: str,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> list[BackupSessionResponse]:
    try:
        device = await service.get_device(device_id)
        if device.user_id != current_user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
        return await service.list_sessions_for_device(device_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
