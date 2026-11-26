from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_current_user, get_media_service
from app.core.config import get_settings
from app.models import User
from app.schemas import HostBindingRequest, HostBindingResponse, HostInfoResponse
from app.services.media import MediaBackupService

router = APIRouter(prefix="/host", tags=["host"])
_settings = get_settings()


@router.get("/info", response_model=HostInfoResponse)
async def host_info() -> HostInfoResponse:
    return HostInfoResponse(
        host_identifier=_settings.host_identifier,
        host_name=_settings.host_name,
        host_description=_settings.host_description,
        api_name=_settings.app_name,
        environment=_settings.environment,
    )


@router.get("/binding", response_model=HostBindingResponse)
async def current_binding(current_user: User = Depends(get_current_user)) -> HostBindingResponse:
    return HostBindingResponse(
        host_identifier=current_user.host_identifier,
        bound=current_user.host_identifier is not None,
        bound_at=current_user.host_bound_at,
    )


@router.post("/binding", response_model=HostBindingResponse)
async def bind_host(
    payload: HostBindingRequest,
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> HostBindingResponse:
    try:
        await service.bind_host(current_user, payload.host_identifier, payload.host_address)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return HostBindingResponse(
        host_identifier=current_user.host_identifier,
        bound=True,
        bound_at=current_user.host_bound_at,
    )


@router.delete("/binding", status_code=status.HTTP_204_NO_CONTENT)
async def unbind_host(
    current_user: User = Depends(get_current_user),
    service: MediaBackupService = Depends(get_media_service),
) -> None:
    await service.unbind_host(current_user)
