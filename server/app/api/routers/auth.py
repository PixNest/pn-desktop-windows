from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_auth_service
from app.schemas import AuthResponse, RefreshTokenRequest, UserLoginRequest, UserRegistrationRequest
from app.services.auth import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=AuthResponse)
async def register(
    payload: UserRegistrationRequest, service: AuthService = Depends(get_auth_service)
) -> AuthResponse:
    try:
        return await service.register(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/login", response_model=AuthResponse)
async def login(
    payload: UserLoginRequest, service: AuthService = Depends(get_auth_service)
) -> AuthResponse:
    try:
        return await service.login(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc


@router.post("/refresh", response_model=AuthResponse)
async def refresh(
    payload: RefreshTokenRequest, service: AuthService = Depends(get_auth_service)
) -> AuthResponse:
    try:
        return await service.refresh(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    payload: RefreshTokenRequest, service: AuthService = Depends(get_auth_service)
) -> None:
    await service.logout(payload)
